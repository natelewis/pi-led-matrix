# Simple test to confirm color
# Red... Green... Blue... (Repeat)
def run(matrix, _):
    """red, green, blue, repeat"""
    while matrix.ready():
        for name in ("red", "green", "blue"):
            if not matrix.ready():
                break
            matrix.reset(matrix.color(name))
            matrix.show()
            matrix.delay(1000)
