"""Microphone selection shared by dictation and the four-second test."""
import sounddevice as sd


def devices(refresh=False):
    # PortAudio snapshots devices at initialization. Only refresh while idle.
    if refresh:
        if sd._initialized:
            sd._terminate()
        sd._initialize()
    hosts = sd.query_hostapis()
    inputs = {}
    for d in sd.query_devices():
        if d['max_input_channels'] < 1:
            continue
        host = hosts[d['hostapi']]['name']
        name = d['name']
        if host == 'MME' and name.startswith('Microsoft Sound Mapper'):
            continue
        if host == 'Windows DirectSound' and name == 'Primary Sound Capture Driver':
            continue
        # Persist a name and backend, since indices can change on reconnect.
        key = f"{name} [{host}]"
        inputs.setdefault(key, []).append(d)
    return inputs


def available():
    return sorted(devices(),key=lambda name: ('[Windows WASAPI]' not in name,name))


def resolve(selection):
    if not selection:
        try:
            return sd.query_devices(kind='input')
        except sd.PortAudioError as exc:
            raise RuntimeError('No default microphone. Connect one and click Refresh.') from exc
    matches = devices().get(selection, [])
    if not matches:
        raise RuntimeError('Selected microphone disconnected. Reconnect or choose another input.')
    if len(matches)>1:
        raise RuntimeError('Multiple microphones share this name. Rename one in system settings.')
    return matches[0]


def start(selection,callback):
    for attempt in range(2):
        if attempt:
            devices(refresh=True)
        try:
            device = resolve(selection)
        except (RuntimeError,sd.PortAudioError):
            if attempt: raise
            continue
        for rate in dict.fromkeys((16000,int(device['default_samplerate']))):
            stream = None
            try:
                # Reduce large legacy input buffers; keep the driver's normal
                # setting on low-latency devices and on the retry path.
                latency = 'low' if not attempt and device.get('default_high_input_latency',0) > .04 else None
                stream = sd.RawInputStream(device=device['index'],samplerate=rate,
                                           latency=latency,channels=1,dtype='int16',callback=callback)
                stream.start()
                return stream, rate
            except sd.PortAudioError as exc:
                if stream is not None:
                    stream.close()
                error = exc
    raise RuntimeError(f"Cannot open microphone. Click Refresh or choose another device. {error}") from error
