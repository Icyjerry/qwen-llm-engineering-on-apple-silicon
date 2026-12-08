"""Old single-lane tap scoring used by the tutorial stage."""


def tap_score(note_ms, press_ms):
    return 100 if abs(note_ms - press_ms) <= 40 else 0
