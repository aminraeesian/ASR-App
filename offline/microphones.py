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


def ordered(inputs, preferred, avoid=()):
    """Prefer the saved endpoint, then Windows default, then other inputs."""
    keys = sorted(inputs, key=lambda key: ('[Windows WASAPI]' not in key,key))
    default = sd.default.device[0]
    keys.sort(key=lambda key: (key in avoid, key != preferred,
                               all(d['index'] != default for d in inputs[key])))
    return keys


def open_input(inputs, preferred, callback, avoid=(), retry=False, cancelled=lambda:False):
    error = None
    for key in ordered(inputs,preferred,avoid):
        for device in inputs[key]:
            for rate in dict.fromkeys((16000,int(device['default_samplerate']))):
                if cancelled():
                    return None
                stream = None
                try:
                    latency = 'low' if not retry and device.get('default_high_input_latency',0) > .04 else None
                    stream = sd.RawInputStream(device=device['index'],samplerate=rate,
                                               latency=latency,channels=1,dtype='int16',callback=callback)
                    if cancelled():
                        stream.close()
                        return None
                    stream.start()
                    return stream,rate,key
                except sd.PortAudioError as exc:
                    if stream is not None:
                        stream.close(ignore_errors=True)
                    error = exc
    if error:
        raise RuntimeError(f"Cannot open any available microphone. {error}") from error
    raise RuntimeError("No microphone available. Waiting for a connection.")


def start(selection,callback):
    for attempt in range(2):
        try:
            stream,rate,_=open_input(devices(refresh=bool(attempt)),selection,callback,retry=bool(attempt))
            return stream,rate
        except (RuntimeError,sd.PortAudioError):
            if attempt: raise
