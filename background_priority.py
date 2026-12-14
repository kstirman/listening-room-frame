"""Optional Linux scheduling for dedicated background threads."""
import os
import sys
import threading


def lower_current_worker(nice):
    """Return the effective nice value, or None when disabled or unavailable."""
    if (type(nice) is not int or not 1 <= nice <= 19 or sys.platform != 'linux'
            or threading.current_thread() is threading.main_thread()):
        return None
    try:
        # Linux applies PRIO_PROCESS to a single native thread ID.
        tid = threading.get_native_id()
        current = os.getpriority(os.PRIO_PROCESS, tid)
        if current < nice:
            os.setpriority(os.PRIO_PROCESS, tid, nice)
            return os.getpriority(os.PRIO_PROCESS, tid)
        return current
    except (AttributeError, OSError):
        # A restricted runtime must still be able to run the job.
        return None
