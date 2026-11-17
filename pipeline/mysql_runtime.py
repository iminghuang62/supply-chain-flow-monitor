"""Private socket names for temporary MySQL servers; clients still use TCP."""

from contextlib import contextmanager
import os
import posixpath
import sys
import tempfile
import uuid


@contextmanager
def isolated_mysql_socket(platform=None):
    """Keep a unique, short POSIX socket directory until the server is stopped.

    macOS TMPDIR and repository paths can exceed the Unix socket length limit.
    A literal /tmp directory avoids that; never use the shared /tmp/mysql.sock.
    Windows --socket names a named pipe, so use a unique name without enabling it.
    """
    platform=sys.platform if platform is None else platform
    if platform=='win32':
        yield 'scfm_mysql_'+uuid.uuid4().hex
    else:
        with tempfile.TemporaryDirectory(prefix='scfm-mysql-',dir='/tmp') as directory:
            name=posixpath.join(directory,'mysql.sock')
            if len(os.fsencode(name))>100:
                raise ValueError('Temporary MySQL socket path exceeds the portable length limit.')
            yield name
