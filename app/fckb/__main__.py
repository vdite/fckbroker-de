"""Start: python -m fckb

Started as root (the usual case in a container on ZimaOS), it first takes ownership of the data directory and
then permanently drops to an unprivileged user (FCKB_UID/FCKB_GID, otherwise PUID/PGID, otherwise 10001).
"""

import os
import sys


def drop_privileges():
    if not hasattr(os, 'geteuid') or os.geteuid() != 0:
        return
    uid = int(os.environ.get('FCKB_UID') or os.environ.get('PUID') or 10001)
    gid = int(os.environ.get('FCKB_GID') or os.environ.get('PGID') or uid)
    if uid == 0:
        sys.exit('Bitte keinen Root-Benutzer für die App verwenden (FCKB_UID/PUID = 0).')
    data = os.environ.get('FCKB_DATA', '/data')
    os.makedirs(data, exist_ok=True)
    for root, dirs, files in os.walk(data):
        for name in [root] + [os.path.join(root, f) for f in files]:
            stat = os.lstat(name)
            if (stat.st_uid, stat.st_gid) != (uid, gid):
                os.lchown(name, uid, gid)
    os.setgroups([])
    os.setgid(gid)
    os.setuid(uid)
    os.chmod(data, 0o700)  # as owner, so no CAP_FOWNER is needed


def main():
    os.umask(0o077)
    drop_privileges()
    from .web import serve
    serve()


if __name__ == '__main__':
    main()
