"""Teaching relation. No I/O. Choices are observations, never attempt numbers."""
def step(ready, signal):
    if not ready and signal == 'quiet':
        return False
    if not ready and signal == 'pulse':
        return True
    if ready and signal == 'reset':
        return False
    raise ValueError('outside declared inputs')
