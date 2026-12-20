"""Run this with Execute Python Script to release the editor callback."""

import builtins

receiver = getattr(builtins, "_gemview_receiver", None)
if receiver:
    receiver.stop()
    del builtins._gemview_receiver
