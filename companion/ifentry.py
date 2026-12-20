"""Read one Windows adapter without enumerating all adapters on every tick."""
import ctypes as C
from ctypes import wintypes as W

class GUID(C.Structure):
    _fields_ = [("a", W.DWORD), ("b", W.WORD), ("c", W.WORD), ("d", C.c_ubyte * 8)]

class Row(C.Structure):
    _fields_ = [
        ("InterfaceLuid", C.c_uint64), ("InterfaceIndex", W.DWORD), ("InterfaceGuid", GUID),
        ("Alias", W.WCHAR * 257), ("Description", W.WCHAR * 257),
        ("PhysicalAddressLength", W.DWORD), ("PhysicalAddress", C.c_ubyte * 32),
        ("PermanentPhysicalAddress", C.c_ubyte * 32),
        *[(k, W.DWORD) for k in "Mtu Type TunnelType MediaType PhysicalMediumType AccessType DirectionType".split()],
        ("InterfaceAndOperStatusFlags", C.c_ubyte),
        ("OperStatus", W.DWORD), ("AdminStatus", W.DWORD), ("MediaConnectState", W.DWORD),
        ("NetworkGuid", GUID), ("ConnectionType", W.DWORD),
        *[(k, C.c_uint64) for k in (
            "TransmitLinkSpeed ReceiveLinkSpeed InOctets InUcastPkts InNUcastPkts InDiscards "
            "InErrors InUnknownProtos InUcastOctets InMulticastOctets InBroadcastOctets OutOctets "
            "OutUcastPkts OutNUcastPkts OutDiscards OutErrors OutUcastOctets OutMulticastOctets "
            "OutBroadcastOctets OutQLen").split()]
    ]

if C.sizeof(C.c_void_p) != 8 or C.sizeof(Row) != 1352:
    raise ImportError('MIB_IF_ROW2 requires the verified Windows x64 layout')
dll = C.WinDLL("iphlpapi")
lookup = dll.ConvertInterfaceAliasToLuid
lookup.argtypes = [W.LPCWSTR, C.POINTER(C.c_uint64)]
lookup.restype = W.DWORD
fetch = dll.GetIfEntry2
fetch.argtypes = [C.POINTER(Row)]
fetch.restype = W.DWORD

def resolve(alias):
    luid = C.c_uint64()
    err = lookup(alias, C.byref(luid))
    if err:
        raise C.WinError(err)
    return luid.value

def counters(alias, luid):
    row = Row(InterfaceLuid=luid)
    err = fetch(C.byref(row))
    if err:
        raise C.WinError(err)
    if row.Alias != alias or row.InterfaceLuid != luid:
        raise OSError("Interface identity changed, rediscovery needed")
    return row.InOctets, row.OutOctets, row.OperStatus == 1
