class OutputWrapper:
    """
    Minimal output wrapper used by migration questioners.
    """

    def __init__(self, out, ending="\n"):
        self.out = out
        self.ending = ending

    def write(self, msg="", ending=None):
        end = self.ending if ending is None else ending
        self.out.write(f"{msg}{end}")
