"""Start: python -m fckb

Started as root (the usual case in a container on ZimaOS), it first takes ownership of the data directory and
then permanently drops to an unprivileged user (FCKB_UID/FCKB_GID, otherwise PUID/PGID, otherwise 10001).
"""

import os
import stat
import sys


def take_over(path, uid, gid):
    """Give path and everything below it to uid:gid.

    The container runs without CAP_DAC_READ_SEARCH, so root may only list directories it owns (e.g. not a 700
    folder of the ZimaOS user after a move). Each directory therefore first goes to root, gets owner rights,
    is listed, and is handed over at the end. Symlinks are not followed.
    """
    info = os.lstat(path)
    if stat.S_ISDIR(info.st_mode):
        os.lchown(path, 0, 0)
        os.chmod(path, 0o700)  # allowed as owner, no CAP_FOWNER needed
        for name in os.listdir(path):
            take_over(os.path.join(path, name), uid, gid)
        os.lchown(path, uid, gid)
    elif (info.st_uid, info.st_gid) != (uid, gid):
        os.lchown(path, uid, gid)


def drop_privileges():
    if not hasattr(os, 'geteuid') or os.geteuid() != 0:
        return
    uid = int(os.environ.get('FCKB_UID') or os.environ.get('PUID') or 10001)
    gid = int(os.environ.get('FCKB_GID') or os.environ.get('PGID') or uid)
    if uid == 0:
        sys.exit('Bitte keinen Root-Benutzer für die App verwenden (FCKB_UID/PUID = 0).')
    data = os.environ.get('FCKB_DATA', '/data')
    os.makedirs(data, exist_ok=True)
    take_over(data, uid, gid)
    os.setgroups([])
    os.setgid(gid)
    os.setuid(uid)


def main():
    os.umask(0o077)
    drop_privileges()
    from .web import serve
    serve()


if __name__ == '__main__':
    main()
