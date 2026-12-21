from concurrent.futures import ThreadPoolExecutor

# state, input classes, priority, successor
RULES = {
    'open': ('start', ['tick'], 0, 'check'),
    'good': ('check', ['ok'], 0, 'pair'),
    'bad': ('check', ['dim'], 0, 'fix'),
    'retry': ('fix', ['tick'], 0, 'again'),
    'pass2': ('again', ['ok'], 0, 'pair'),
    'join': ('pair', ['tick'], 0, 'save'),
    'give': ('save', ['tick'], 0, 'end'),
}

def run(pixel, album):
    state = 'start'
    while state != 'end':
        event = ('dim' if pixel < 128 else 'ok') if state in ('check','again') else 'tick'
        choices = [(p,key,t) for key,(s,c,p,t) in RULES.items() if s == state and event in c]
        top = max(p for p,_,_ in choices)
        (_,key,target), = [c for c in choices if c[0] == top]
        if state == 'fix':
            pixel = 128
        if state == 'pair':
            with ThreadPoolExecutor(2) as pool:
                original = pool.submit(bytes, [pixel])
                preview = pool.submit(bytes, [pixel // 2])
                parts = (original.result(), preview.result())
        if state == 'save':
            album['photo'] = parts
            assert album['photo'] == (bytes([pixel]), bytes([pixel // 2]))
        yield key
        state = target
