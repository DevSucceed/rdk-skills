"""Personal access token for the MANUAL project on the internal Jira server."""

import ctypes as ct
from ctypes import wintypes as wt
import getpass
import os
import sys
import warnings

from rdk_site import origin


def target(base):
    # Match the original per-server Windows entry so an upgrade needs no new PAT.
    return f"rdk-jira:{origin(base)}/MANUAL"


_GENERIC = 1  # CRED_TYPE_GENERIC
_LOCAL_MACHINE = 2  # CRED_PERSIST_LOCAL_MACHINE, same user on this computer
_NOT_FOUND = 1168
_NO_LOGON_SESSION = 1312


class _Credential(ct.Structure):
    # Layout of CREDENTIALW in wincred.h
    _fields_ = [
        ("Flags", wt.DWORD), ("Type", wt.DWORD), ("TargetName", wt.LPWSTR),
        ("Comment", wt.LPWSTR), ("LastWritten", wt.FILETIME),
        ("CredentialBlobSize", wt.DWORD), ("CredentialBlob", wt.LPVOID),
        ("Persist", wt.DWORD), ("AttributeCount", wt.DWORD),
        ("Attributes", wt.LPVOID), ("TargetAlias", wt.LPWSTR), ("UserName", wt.LPWSTR),
    ]


def _wincred():
    if sys.platform != "win32":
        raise ValueError("Saving and forgetting tokens require Windows. Use JIRA_PAT instead.")
    api = ct.WinDLL("advapi32.dll", use_last_error=True)
    ptr = ct.POINTER(_Credential)
    api.CredReadW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ct.POINTER(ptr)]
    api.CredWriteW.argtypes = [ptr, wt.DWORD]
    api.CredDeleteW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD]
    api.CredReadW.restype = api.CredWriteW.restype = api.CredDeleteW.restype = wt.BOOL
    api.CredFree.argtypes = [wt.LPVOID]
    api.CredFree.restype = None
    return api


def _validate(token: str) -> str:
    if not token or any(not "!" <= c <= "~" for c in token):
        raise ValueError("Enter the Jira PAT alone, without spaces or the Bearer prefix.")
    return token


def prompt_token(base) -> str:
    """Read an unrecorded PAT. Never fall back to echoing input."""
    if not sys.stdin or not sys.stdin.isatty():
        raise ValueError("No interactive terminal. Set JIRA_PAT or save a PAT from PowerShell.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            return _validate(getpass.getpass(f"Jira PAT for {origin(base)} (hidden): "))
        except (getpass.GetPassWarning, EOFError):
            raise ValueError("Cannot prompt securely. Run in a terminal or set JIRA_PAT.") from None


def _saved_token(base) -> str | None:
    if sys.platform != "win32":
        return None
    api = _wincred()
    ptr = ct.POINTER(_Credential)()
    if not api.CredReadW(target(base), _GENERIC, 0, ct.byref(ptr)):
        error = ct.get_last_error()
        if error in (_NOT_FOUND, _NO_LOGON_SESSION):
            return None
        raise ct.WinError(error)
    try:
        item = ptr.contents
        if not item.CredentialBlob or not item.CredentialBlobSize:
            raise ValueError("Empty saved Jira token. Save a new PAT.")
        data = ct.string_at(item.CredentialBlob, item.CredentialBlobSize)
        return _validate(data.decode("utf-16-le", errors="replace"))
    finally:
        api.CredFree(ptr)


def get_token(base, *, allow_prompt: bool = True) -> str:
    """Resolve the PAT without changing stored credentials."""
    token = os.environ.get("JIRA_PAT")
    if token:
        return _validate(token)
    saved = _saved_token(base)
    if saved:
        return saved
    if not allow_prompt:
        raise ValueError("未配置 Jira PAT。请在 Windows 本机运行 connect-jira.cmd，"
                         "或在本地环境中配置 JIRA_PAT。请勿在聊天中发送令牌。")
    return prompt_token(base)


def save_token(base, token: str) -> None:
    """Explicit setup only, after verifying this token against Jira."""
    data = _validate(token).encode("utf-16-le")
    api = _wincred()
    blob = ct.create_string_buffer(data)
    item = _Credential(Type=_GENERIC, TargetName=target(base), UserName="Jira PAT",
                       Persist=_LOCAL_MACHINE, CredentialBlobSize=len(data),
                       CredentialBlob=ct.addressof(blob))
    try:
        if not api.CredWriteW(ct.byref(item), 0):
            raise ct.WinError(ct.get_last_error())
    finally:
        ct.memset(blob, 0, len(blob))


def forget_token(base) -> None:
    """Remove this tool's local copy only. Jira revocation is a separate action."""
    api = _wincred()
    if not api.CredDeleteW(target(base), _GENERIC, 0):
        error = ct.get_last_error()
        if error != _NOT_FOUND:
            raise ct.WinError(error)
