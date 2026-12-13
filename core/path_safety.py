"""
GameOptimizerPro — who else may change the app's files?

A task that starts the app with administrator rights hands those rights to whoever can change its files.
In the own user folder that is only the own account; a folder directly on a drive (C:\\Tools, D:\\Games) is
writable for every account of the PC unless someone changed that.
"""

from __future__ import annotations

import os

# change the content, add files, delete / rename, change the rights, take it over, GENERIC_WRITE, GENERIC_ALL
_WRITE = 0x2 | 0x4 | 0x40 | 0x10000 | 0x40000 | 0x80000 | 0x40000000 | 0x10000000
_INHERIT_ONLY = 0x8
# SYSTEM, Administrators, CREATOR OWNER, OWNER RIGHTS, TrustedInstaller
_TRUSTED = {"S-1-5-18", "S-1-5-32-544", "S-1-3-0", "S-1-3-4",
            "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464"}


def _own_sid() -> str:
    import win32api
    import win32con
    import win32security
    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
    return win32security.ConvertSidToStringSid(win32security.GetTokenInformation(token, win32security.TokenUser)[0])


def others_can_write(paths) -> list[str]:
    """Those of `paths` that another account may change — also one whose rights can't be read."""
    out = []
    try:
        import win32security
        trusted = _TRUSTED | {_own_sid()}
    except Exception:
        return list(paths)
    for p in paths:
        try:
            sd = win32security.GetNamedSecurityInfo(os.path.abspath(p), win32security.SE_FILE_OBJECT,
                                                    win32security.DACL_SECURITY_INFORMATION)
            acl = sd.GetSecurityDescriptorDacl()
            if acl is None:                               # no list at all: everybody may do everything
                out.append(p)
                continue
            for i in range(acl.GetAceCount()):
                ace = acl.GetAce(i)
                (kind, flags), mask, sid = ace[0], ace[1], ace[-1]
                if (kind == win32security.ACCESS_ALLOWED_ACE_TYPE and not flags & _INHERIT_ONLY and mask & _WRITE
                        and win32security.ConvertSidToStringSid(sid) not in trusted):
                    out.append(p)
                    break
        except Exception:
            out.append(p)
    return out
