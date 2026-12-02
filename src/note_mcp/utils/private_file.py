"""Writing files that only their owner may use, such as files holding login cookies."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TextIO

from note_mcp.utils.cleanup import close_noting_failure

# Readable and writable only by the owner
PRIVATE_FILE_MODE = 0o600


@contextmanager
def replace_with_private_file(path: Path) -> Iterator[TextIO]:
    """Replace path with a file of mode 600, whatever the umask.

    The content is written to a temporary file in path's directory, which
    replaces path when the block ends. When the block or the replacement fails,
    the previous file is left as it was and the temporary file is removed. A
    path that is a symbolic link is replaced by a regular file; the link's
    target is not changed.

    Args:
        path: The file to create or replace. Its directory must exist.

    Yields:
        The UTF-8 text file to write to, already of mode 600.

    Raises:
        OSError: If the mode cannot be set or the file cannot be written.
    """
    # Not written into the existing file: whoever opened it while it was readable
    # by others could read the new content even after its mode is narrowed
    fd, temp_name = tempfile.mkstemp(prefix=f"{path.name}.", dir=path.parent)
    temp_file = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            # mkstemp's 0o600 is not enough: the umask can take bits away from it
            os.fchmod(f.fileno(), PRIVATE_FILE_MODE)
            yield f
        temp_file.replace(path)
    except BaseException as e:
        close_noting_failure(f"Removing the temporary file {temp_file}", temp_file.unlink, e)
        raise
