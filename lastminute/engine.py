"""Capture engine: encodes continuously into a ring buffer in RAM and writes
the last N seconds to an MP4 file on request.

The buffer always holds the original resolution. Scaling happens when saving,
so the resolution can be chosen after the fact without losing the buffer.
"""
import os
import subprocess
import threading
import time
from collections import deque

import gi
gi.require_version("Gst", "1.0")
gi.require_version("GstApp", "1.0")
gi.require_version("GstVideo", "1.0")
from gi.repository import Gst, GstApp, GstVideo  # noqa: E402,F401

from . import denoise, mp4  # noqa: E402

Gst.init(None)
SECOND = Gst.SECOND
SPEAKER, MIC = 0, 1


class EngineError(Exception):
    pass


def gst_version():
    return ".".join(str(n) for n in Gst.version()[:3])


def has(element):
    return Gst.ElementFactory.find(element) is not None


def element(name, **props):
    """Launch text with only those properties that the installed version has."""
    e = Gst.ElementFactory.make(name)
    if e is None:
        return ""
    text = name
    for key, value in props.items():
        key = key.replace("_", "-")
        if e.find_property(key):
            text += f" {key}={value}"
    return text


VA = "video/x-raw(memory:VAMemory),format=NV12"
RAW = "video/x-raw,format=NV12"
SOFT = "videoconvert n-threads=4 ! videoscale add-borders=false"
# The defaults of vah264enc only reach 47 fps in 4K on an RX 7900 XTX;
# target-usage=7 with one reference frame reaches 103 fps.
_VA = dict(rate_control="cqp", qpi=21, qpp=23, b_frames=0, key_int_max=240, target_usage=7, ref_frames=1)


def _encoders():
    """(name, launch text, raw caps in front of it, converter), best first"""
    return [
        ("vah264enc", element("vah264enc", **_VA), VA, "vapostproc"),
        ("vah264lpenc", element("vah264lpenc", **_VA), VA, "vapostproc"),
        ("nvh264enc", element("nvh264enc", rc_mode="constqp", qp_const=23, bframes=0, gop_size=240,
                              zerolatency="true"), RAW, SOFT),
        ("vaapih264enc", element("vaapih264enc", rate_control="cqp", init_qp=22, keyframe_period=240,
                                 max_bframes=0), RAW, SOFT),
        ("x264enc", element("x264enc", speed_preset="veryfast", tune="zerolatency", quantizer=23,
                            key_int_max=240, **{"pass": "quant"}), RAW, SOFT),
        ("openh264enc", element("openh264enc", complexity="low", bitrate=20000000, gop_size=240),
         "video/x-raw,format=I420", SOFT),
    ]


def works(text):
    """Runs a short pipeline: an installed encoder may still lack the hardware."""
    try:
        pipe = Gst.parse_launch(text)
    except Exception:
        return False
    try:
        pipe.set_state(Gst.State.PLAYING)
        msg = pipe.get_bus().timed_pop_filtered(5 * SECOND, Gst.MessageType.EOS | Gst.MessageType.ERROR)
        return msg is not None and msg.type == Gst.MessageType.EOS
    finally:
        pipe.set_state(Gst.State.NULL)


_picked = {}


def pick_encoder(force=None):
    if force not in _picked:
        for name, enc, caps, conv in _encoders():
            if force in (None, name) and enc and works(
                    "videotestsrc num-buffers=3 ! video/x-raw,format=NV12,width=640,height=360,framerate=30/1 "
                    f"! {conv} ! {caps} ! {enc} ! h264parse ! fakesink"):
                _picked[force] = name, enc, caps, conv
                break
        else:
            raise EngineError("No working H.264 encoder found (GStreamer: va, nvcodec, x264 or openh264)")
    return _picked[force]


def pick_audio():
    """(encoder, parser and caps) for MP4"""
    aac = "aacparse ! audio/mpeg,mpegversion=4,stream-format=raw"
    for enc, parse in ((element("fdkaacenc", bitrate=192000), aac), (element("avenc_aac", bitrate=192000), aac),
                       (element("voaacenc", bitrate=192000), aac),
                       (element("opusenc", bitrate=160000), "opusparse")):
        if enc and has(parse.split()[0]):
            return enc, parse
    return None


def _devices():
    factory = Gst.DeviceProviderFactory.find("pulsedeviceprovider")
    provider = factory and factory.get()
    return provider.get_devices() if provider else []


def audio_devices():
    """([(name, description)] of the speakers, the same of the microphones)"""
    speakers, mics = [], []
    for d in _devices():
        e = d.create_element(None)
        name = e.get_property("device") if e else None
        if not name:
            continue
        if d.has_classes("Audio/Sink"):
            speakers.append((name, d.get_display_name()))
        elif not name.endswith(".monitor"):
            mics.append((name, d.get_display_name()))
    return speakers, mics


def _on_pipewire():
    """Is the PulseAudio server really PipeWire?"""
    try:
        out = subprocess.run(["pactl", "info"], capture_output=True, text=True, timeout=3,
                             env={**os.environ, "LC_ALL": "C"}).stdout
        return "on PipeWire" in out
    except FileNotFoundError:           # no pactl: only PipeWire gives its devices this property
        return any(d.get_properties() and d.get_properties().has_field("node.name") for d in _devices())
    except (OSError, subprocess.SubprocessError):
        return False


def scaled(width, height, wanted):
    """Size of a clip with the wanted height (None or 0 = original); never larger
    than the original, and even, because H.264 needs that."""
    if not wanted or wanted >= height:
        return width, height
    h = max(2, wanted // 2 * 2)
    return max(2, round(width * h / height / 2) * 2), h


def memory_limit():
    """At most an eighth of the RAM."""
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") // 8
    except (ValueError, OSError):
        return 1 << 30


class Track:
    """Encoded packets of one stream, trimmed to the wanted length."""

    def __init__(self):
        self.items = deque()      # (pts, is_keyframe, Gst.Buffer)
        self.caps = None
        self.bytes = 0

    def clear(self):
        self.items.clear()
        self.bytes = 0

    def add(self, sample):
        buf, caps = sample.get_buffer(), sample.get_caps()
        # Encoders shift their timestamps (x264/va: +1000 h); only the running
        # time is comparable between picture and sound.
        pts = sample.get_segment().to_running_time(Gst.Format.TIME, buf.pts)
        if buf.pts == Gst.CLOCK_TIME_NONE or pts == Gst.CLOCK_TIME_NONE:
            return
        if self.caps is None or not caps.is_equal(self.caps):
            self.clear()          # e.g. the monitor changed its resolution
            self.caps = caps
        key = not buf.has_flags(Gst.BufferFlags.DELTA_UNIT)
        if not self.items and not key:
            return
        self.items.append((pts, key, buf.copy_deep()))
        self.bytes += buf.get_size()

    def pop(self):
        self.bytes -= self.items.popleft()[2].get_size()


class Moment:
    """What was in the buffer when saving was asked for, plus the packets that
    were still inside the encoders at that time."""

    def __init__(self, seconds, end, tracks):
        self.seconds, self.end = seconds, end
        self.caps = [t.caps for t in tracks]
        self.items = [[x for x in t.items if x[0] < end] for t in tracks]
        self.open = {i for i, t in enumerate(tracks) if t.items and t.items[-1][0] < end}
        self.ready = threading.Event()
        self.fed_pts = None       # newest picture given to the encoder, if recording stopped

    def add(self, i, track):
        """A new packet has arrived in track number i."""
        if i in self.open:
            if track.caps is self.caps[i] and track.items and track.items[-1][0] < self.end:
                self.items[i].append(track.items[-1])
            else:
                self.open.discard(i)


class Recorder:
    """on_error(text, source) is called from a GStreamer thread; source is SPEAKER,
    MIC (the recording goes on without it) or None for the picture."""

    def __init__(self, seconds=60, on_error=None, max_bytes=None):
        self.seconds = seconds
        self.on_error = on_error or (lambda text, source: None)
        self.max_bytes = max_bytes or memory_limit()
        self.has_sound = False
        self.lock = threading.Lock()
        self.video, self.audio = Track(), Track()
        self.pipeline = None
        self.moments = []                  # that still wait for packets
        self._reset()
        self.links, self.probe = [], None
        self.volumes = [1.0, 1.0]
        self.denoise, self.filter = False, None
        self._pending_devices = {}

    def _reset(self):
        self.last_key_request = 0
        self.fed = self.fed_pts = self.got = 0     # pictures into and out of the encoder
        self.rates = deque(maxlen=6)               # (fed, got), once per second

    # ---------- recording ----------
    def start(self, source, fps=60, system_audio=True, microphone=False, encoder=None):
        """source: GStreamer launch text that delivers raw video.
        system_audio, microphone: False, True (default device) or a device name"""
        if not isinstance(fps, int) or isinstance(fps, bool) or fps <= 0:
            raise EngineError("Invalid frame rate")
        self.stop()
        _, enc, raw, conv = pick_encoder(encoder)
        video = (f"{source} ! identity name=limit silent=true "
                 "! queue leaky=downstream max-size-buffers=4 max-size-bytes=0 max-size-time=0 "
                 f"! {conv} ! capsfilter name=size caps=\"{raw}\" ! {enc} "
                 "! h264parse ! video/x-h264,stream-format=avc,alignment=au "
                 "! appsink name=v sync=false emit-signals=true ")
        self._pending_devices = {}
        sound = self._audio_text(system_audio, microphone)
        # without a sound server the picture alone is better than nothing
        for text in ([video + sound] if sound else []) + [video]:
            if self._launch(text, fps):
                self.has_sound = bool(sound) and text != video
                return
        raise EngineError("Recording could not be started")

    def _launch(self, text, fps):
        try:
            pipe = Gst.parse_launch(text)
        except Exception as e:
            raise EngineError(str(e)) from e
        for kind, dev in self._pending_devices.items():
            src = pipe.get_by_name(f"snd{kind}")
            if src:
                src.set_property("device", dev)
        self.pipeline = pipe
        clean = pipe.get_by_name("clean")
        self.filter = denoise.Filter(clean, self.denoise) if clean else None
        for name, track in (("v", self.video), ("a", self.audio)):
            sink = pipe.get_by_name(name)
            if sink:
                self.links.append((sink, sink.connect("new-sample", self._on_sample, track)))
        self._limit_size(pipe)
        self.probe = self._limit_rate(pipe.get_by_name("limit").get_static_pad("src"), fps)
        # one clock for everything, so that sound and picture stay in sync
        pipe.use_clock(Gst.SystemClock.obtain())
        if pipe.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            self.stop()
            return False
        threading.Thread(target=self._watch, args=(pipe,), daemon=True).start()
        return True

    @staticmethod
    def _limit_size(pipe, most=4096):
        """H.264 hardware ends at 4096 pixels; H.264 4:2:0 also needs even dimensions."""
        size = pipe.get_by_name("size")
        plain = size.get_property("caps").to_string()

        def probe(_pad, info):
            event = info.get_event()
            if event.type == Gst.EventType.CAPS:
                s = event.parse_caps().get_structure(0)
                ok_w, w = s.get_int("width")
                ok_h, h = s.get_int("height")
                text = plain
                if ok_w and ok_h and w > 0 and h > 0:
                    if max(w, h) > most:
                        f = most / max(w, h)
                        tw = max(2, round(w * f / 2) * 2)
                        th = max(2, round(h * f / 2) * 2)
                    else:
                        tw = max(2, w // 2 * 2)
                        th = max(2, h // 2 * 2)
                    if (tw, th) != (w, h):
                        text += f",width={tw},height={th},pixel-aspect-ratio=1/1"
                size.set_property("caps", Gst.Caps.from_string(text))
            return Gst.PadProbeReturn.OK
        pipe.get_by_name("limit").get_static_pad("sink").add_probe(
            Gst.PadProbeType.EVENT_DOWNSTREAM, probe)

    def _limit_rate(self, pad, fps):
        """Drops frames above fps. videorate's max-rate has no effect on screen
        streams, because their frame rate is variable."""
        if fps <= 0:
            raise EngineError("Invalid frame rate")
        period, due, seg = SECOND // fps, 0, None

        def probe(_pad, info):
            nonlocal due, seg
            kind = info.type
            if kind & Gst.PadProbeType.EVENT_DOWNSTREAM:
                event = info.get_event()
                if event.type == Gst.EventType.SEGMENT:
                    seg, due = event.parse_segment(), 0      # its times may start again at 0
                return Gst.PadProbeReturn.OK
            pts = info.get_buffer().pts
            if pts == Gst.CLOCK_TIME_NONE:
                return Gst.PadProbeReturn.OK
            if pts + period // 10 < due:
                return Gst.PadProbeReturn.DROP
            due = max(due + period, pts)      # keeps the average, forgets pauses
            rpts = seg.to_running_time(Gst.Format.TIME, pts) if seg is not None else pts
            if rpts == Gst.CLOCK_TIME_NONE:
                rpts = pts
            with self.lock:
                self.fed, self.fed_pts = self.fed + 1, rpts
            return Gst.PadProbeReturn.OK
        return pad, pad.add_probe(Gst.PadProbeType.BUFFER | Gst.PadProbeType.EVENT_DOWNSTREAM, probe)

    def set_volume(self, kind, volume):
        """kind: SPEAKER or MIC, volume: 0 to 2 (1 = unchanged). Works while recording."""
        self.volumes[kind] = volume
        element = self.pipeline and self.pipeline.get_by_name(f"vol{kind}")
        if element:
            element.set_property("volume", volume)

    def set_denoise(self, on):
        """Noise suppression of the microphone. Works while recording."""
        self.denoise = on
        if self.filter:
            self.filter.on = on

    def _audio_text(self, system, mic):
        self._pending_devices = {}
        codec = pick_audio()
        if not (system or mic) or not codec or not has("pulsesrc"):
            return ""
        pcm = "audio/x-raw,rate=48000,channels=2"
        clean = mic and denoise.available()
        wait = f" latency={denoise.LATENCY}" if clean else ""
        text = (f"audiomixer name=mix{wait} ! audioconvert ! {pcm} ! {codec[0]} ! {codec[1]} "
                "! appsink name=a sync=false emit-signals=true ")
        sources = []
        if isinstance(system, str):
            self._pending_devices[SPEAKER] = f"{system}.monitor"
            sources.append((SPEAKER, ""))
        elif system:
            # PipeWire follows the default device, also when it changes later
            sources.append((SPEAKER, 'stream-properties="props,stream.capture.sink=(string)true"'
                            if _on_pipewire() else 'device="@DEFAULT_MONITOR@"'))
        if mic:
            chosen = isinstance(mic, str)
            if chosen:
                self._pending_devices[MIC] = mic
            # When a chosen microphone is unplugged, PipeWire would silently go on with
            # another one. Nobody expects that, so this one must fail instead.
            sources.append((MIC, 'stream-properties="props,node.dont-reconnect=(string)true"' if chosen else ""))
        # re-timestamp: the default (skew) counts back from the clock. If sound is already
        # waiting when the clock starts, that number wraps around and the source is stamped
        # years ahead: the mixer then leaves it out for good, without any error.
        for kind, src in sources:
            form = f"{denoise.Filter.CAPS} ! identity name=clean silent=true ! audioconvert" if clean and kind == MIC else pcm
            text += (f"pulsesrc name=snd{kind} {src} provide-clock=false slave-method=re-timestamp "
                     "client-name=LastMinute "
                     f"! queue ! audioconvert ! audioresample ! {form} "
                     f"! volume name=vol{kind} volume={self.volumes[kind]} ! mix. ")
        return text

    def _watch(self, pipe):
        """Waits for errors. (A sync handler that returns DROP leaks every message.)"""
        bus, lost = pipe.get_bus(), False
        while pipe is self.pipeline:
            msg = bus.timed_pop_filtered(SECOND // 4, Gst.MessageType.ERROR | Gst.MessageType.EOS)
            if msg is None or pipe is not self.pipeline:
                continue
            if msg.type == Gst.MessageType.ERROR:
                source = {"snd0": SPEAKER, "snd1": MIC}.get(msg.src.get_name())
                if source == MIC and lost:
                    continue              # it reports the same loss more than once
                self.on_error(msg.parse_error()[0].message, source)
                if source == MIC:
                    lost = True
                    continue              # the mixer goes on without it
            else:
                self.on_error("The screen stream has ended", None)
            return

    def _on_sample(self, sink, track):
        sample = sink.emit("pull-sample")
        if sample is None:
            return Gst.FlowReturn.OK
        with self.lock:
            track.add(sample)
            for m in self.moments[:]:
                m.add(0 if track is self.video else 1, track)
                if not m.open:
                    self.moments.remove(m)
                    m.ready.set()
            self._trim()
            self.got += track is self.video
        pts = sample.get_buffer().pts
        if track is self.video and pts != Gst.CLOCK_TIME_NONE:
            if pts < self.last_key_request:
                self.last_key_request = 0
            if pts - self.last_key_request >= SECOND:
                # One keyframe per second: clips can only start at a keyframe.
                with self.lock:
                    self.last_key_request = pts
                    self.rates.append((self.fed, self.got))
                sink.get_static_pad("sink").push_event(
                    GstVideo.video_event_new_upstream_force_key_unit(Gst.CLOCK_TIME_NONE, True, 0))
        return Gst.FlowReturn.OK

    def _trim(self):
        v, a = self.video.items, self.audio.items
        if not v:
            return
        limit = v[-1][0] - (self.seconds + 1) * SECOND      # snapshot() needs a moment
        # drop the oldest group of pictures once the next one covers the limit
        while True:
            nxt = next((i for i in range(1, len(v)) if v[i][1]), None)
            full = self.video.bytes > self.max_bytes
            if nxt is None or (v[nxt][0] > limit and not full):
                break
            for _ in range(nxt):
                self.video.pop()
        while a and a[0][0] < v[0][0]:
            self.audio.pop()

    def stop(self):
        pipe, self.pipeline = self.pipeline, None
        if pipe:
            pipe.set_state(Gst.State.NULL)
            # otherwise Python and GStreamer keep each other (and files) alive
            for sink, link in self.links:
                sink.disconnect(link)
            self.links = []
            if self.probe:
                pad, probe = self.probe
                pad.remove_probe(probe)
                self.probe = None
            if self.filter:
                self.filter.remove()
                self.filter = None
        with self.lock:
            self.video, self.audio = Track(), Track()
            for m in self.moments:             # nothing more will come
                m.fed_pts = self.fed_pts
                m.ready.set()
            self.moments = []
            self._reset()

    # ---------- state ----------
    @property
    def running(self):
        return self.pipeline is not None

    def buffered(self):
        with self.lock:
            v = self.video.items
            return min(self.seconds, (v[-1][0] - v[0][0]) / SECOND) if v else 0.0

    def slow(self):
        """Does the encoder lose pictures because it cannot keep up?"""
        with self.lock:
            v = self.video.items
            if not v:
                return False
            if self.fed_pts - v[-1][0] > SECOND:
                return True
            if len(self.rates) < self.rates.maxlen:
                return False
            fed, got = (b - a for a, b in zip(self.rates[0], self.rates[-1]))
            return got < 0.8 * fed

    def memory(self):
        with self.lock:
            return self.video.bytes + self.audio.bytes

    def size(self):
        with self.lock:
            if not self.video.caps:
                return 0, 0
            s = self.video.caps.get_structure(0)
            return s.get_int("width")[1], s.get_int("height")[1]

    # ---------- saving ----------
    def save(self, path, height=None, seconds=None):
        return self.write(self.snapshot(seconds), path, height)

    def snapshot(self, seconds=None):
        return self.complete(self.freeze(seconds))

    def freeze(self, seconds=None):
        """Marks the last seconds before this very moment, without waiting. Recording
        goes on and the buffer stays as it is, so the same moment can be saved again."""
        pipe = self.pipeline
        clock = pipe and pipe.get_clock()
        if not clock:
            raise EngineError("Nothing recorded yet")
        with self.lock:
            moment = Moment(seconds or self.seconds, clock.get_time() - pipe.get_base_time(),
                            (self.video, self.audio))
            if not moment.items[0]:
                raise EngineError("Nothing recorded yet")
            if moment.open:
                self.moments.append(moment)
            else:
                moment.ready.set()
        return moment

    def complete(self, moment, timeout=10):
        """Waits until the encoders have delivered the end of the moment (blocking) and
        returns what write() needs. The end is only cut off if it never arrives."""
        seconds, end = moment.seconds, moment.end
        limit = time.monotonic() + timeout
        before, quiet, late = None, 0, False
        while not moment.ready.wait(0.05):
            with self.lock:
                now = [len(x) for x in moment.items]
                late = 0 in moment.open and self.fed_pts > moment.items[0][-1][0] + SECOND // 200
            quiet = quiet + 1 if now == before else 0
            before = now
            if quiet >= 6 and not late:       # a still picture or a silent device
                break
            if time.monotonic() > limit:
                late = 0 in moment.open
                break
        with self.lock:
            if moment.fed_pts is not None:
                late = moment.fed_pts > moment.items[0][-1][0] + SECOND // 200
            if moment in self.moments:
                self.moments.remove(moment)
            video, audio = moment.items
            vcaps, acaps = moment.caps
            if late and 0 in moment.open:     # never promise pictures that are not there
                end = min(end, video[-1][0] + SECOND // 60)
                audio = [x for x in audio if x[0] < end]
        start = max(end - round(seconds * SECOND), video[0][0], audio[0][0] if audio else 0)
        # Pictures can only be decoded from a keyframe on, so the packets begin
        # a little earlier; write() hides everything before start.
        video = video[max(i for i, x in enumerate(video) if x[1] and x[0] <= start):]
        audio = audio[max((i for i, x in enumerate(audio) if x[0] <= start), default=0):]
        return video, audio, vcaps, acaps, start, end

    def write(self, snapshot, path, height=None, strict=False, timeout=None):
        """Writes a snapshot to path (blocking). height=None or >= the original
        height keeps the original picture. strict: nothing from before the start stays
        in the file, not even hidden; that needs encoding again."""
        video, audio, vcaps, acaps, start, end = snapshot
        timeout = timeout or 600 + 10 * (end - start) // SECOND
        s = vcaps.get_structure(0)
        w, h = s.get_int("width")[1], s.get_int("height")[1]
        parse = "opusparse" if acaps and "opus" in acaps.get_structure(0).get_name() else "aacparse"
        scale = [""]
        if height and height < h:
            scale = self._scalers(*scaled(w, h, height))
        elif strict:
            scale = self._scalers(w, h)
        if strict:
            start = next((x[0] for x in video if x[0] >= start), start)
            audio = [x for x in audio if x[0] >= start]
        for i, middle in enumerate(scale):
            text = (f"appsrc name=v format=time ! h264parse {middle} ! queue ! mux. "
                    "mp4mux name=mux faststart=true ! filesink name=out ")
            if audio:
                text += f"appsrc name=a format=time ! {parse} ! queue ! mux. "
            # when encoding again, the clip can begin with exactly the right picture
            first = max(x[0] for x in video if x[0] <= start) if middle else video[0][0]
            try:
                return self._write(text, path, (("v", vcaps, video), ("a", acaps, audio)),
                                   first, start, end, timeout)
            except EngineError:
                if i + 1 == len(scale):
                    raise

    @staticmethod
    def _scalers(width, height):
        """Ways to make the picture smaller, fastest first."""
        size = f"width={width},height={height},pixel-aspect-ratio=1/1"
        cores = max(1, (os.cpu_count() or 2) // 2)       # leave the rest to the game
        # x264 is much faster than a second hardware session next to the recording
        soft = element("x264enc", speed_preset="veryfast", quantizer=21, bframes=0, key_int_max=120,
                       threads=cores, **{"pass": "quant"})
        ways = []
        if soft and has("vah264dec") and has("vapostproc"):
            ways.append(f"! vah264dec ! queue ! vapostproc ! {RAW},{size} ! queue name=cut ! {soft} ! h264parse")
        for dec in ("avdec_h264", "openh264dec", "vah264dec ! vapostproc", "nvh264dec"):
            if not all(has(x) for x in dec.split(" ! ")):
                continue
            if soft:
                ways.append(f"! {dec} ! queue ! {SOFT} ! {RAW},{size} ! queue name=cut ! {soft} ! h264parse")
            _, enc, raw, conv = pick_encoder()
            mid = "" if dec.endswith("vapostproc") and conv == "vapostproc" else f"! {conv} "
            ways.append(f"! {dec} ! queue {mid}! {raw},{size} ! queue name=cut ! {enc} ! h264parse")
        if not ways:
            raise EngineError("No H.264 decoder found, only the original resolution can be saved")
        return list(dict.fromkeys(ways))

    @staticmethod
    def _write(text, path, tracks, first, start, end, timeout):
        """first: time of the first picture in the file, start and end: what is shown"""
        base = min(items[0][0] for _, _, items in tracks if items)
        part, moov = path + ".part", path + ".moov.part"
        try:
            pipe = Gst.parse_launch(text)
        except Exception as e:
            raise EngineError(str(e)) from e
        pipe.get_by_name("out").set_property("location", part)
        # the default is /tmp, which often is a small RAM disk
        pipe.get_by_name("mux").set_property("faststart-file", moov)
        try:
            sources = [(pipe.get_by_name(n), caps, items) for n, caps, items in tracks if items]
            for src, caps, _ in sources:
                src.set_property("caps", caps)
                src.set_property("max-bytes", 0)
            cut = pipe.get_by_name("cut")
            if cut:
                cut.get_static_pad("sink").add_probe(
                    Gst.PadProbeType.BUFFER, lambda _pad, info: Gst.PadProbeReturn.DROP
                    if info.get_buffer().pts + SECOND // 1000 < first - base else Gst.PadProbeReturn.OK)
            pipe.set_state(Gst.State.PLAYING)
            for src, _, items in sources:
                video = src.get_name() == "v"
                for i, (pts, _, buf) in enumerate(items):
                    b = buf.copy()        # shares the data, only the times are new
                    b.pts = pts - base
                    b.dts = b.pts if video else Gst.CLOCK_TIME_NONE
                    b.duration = max(0, (items[i + 1][0] if i + 1 < len(items) else end) - pts)
                    src.emit("push-buffer", b)
                src.emit("end-of-stream")
            msg = pipe.get_bus().timed_pop_filtered(
                timeout * SECOND, Gst.MessageType.EOS | Gst.MessageType.ERROR)
            if msg is None:
                raise EngineError("Saving took too long")
            if msg.type == Gst.MessageType.ERROR:
                raise EngineError(msg.parse_error()[0].message)
            pipe.set_state(Gst.State.NULL)
            begins = {b"vide": first}
            if len(sources) > 1:
                begins[b"soun"] = sources[1][2][0][0]
            mp4.trim(part, {k: (start - t) / SECOND for k, t in begins.items()}, (end - start) / SECOND)
            os.replace(part, path)
            return path
        finally:
            pipe.set_state(Gst.State.NULL)
            for f in (part, moov):
                if os.path.exists(f):
                    os.unlink(f)
