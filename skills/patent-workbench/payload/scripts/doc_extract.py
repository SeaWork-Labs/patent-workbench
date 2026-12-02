# -*- coding: utf-8 -*-
"""Extract text from Word 97-2003 (.doc, OLE2) via FIB + piece table."""
import sys, struct, olefile

def extract_doc(path):
    ole = olefile.OleFileIO(path)
    wd = ole.openstream('WordDocument').read()
    if struct.unpack_from('<H', wd, 0)[0] != 0xA5EC:
        raise ValueError('not a Word binary file')
    nFib = struct.unpack_from('<H', wd, 2)[0]
    flags = struct.unpack_from('<H', wd, 10)[0]
    fWhichTblStm = (flags >> 9) & 1
    fcMin = struct.unpack_from('<i', wd, 0x0018)[0]
    fcMac = struct.unpack_from('<i', wd, 0x001C)[0]
    ccpText = struct.unpack_from('<i', wd, 0x004C)[0]
    fcClx = struct.unpack_from('<i', wd, 0x01A2)[0]
    lcbClx = struct.unpack_from('<i', wd, 0x01A6)[0]
    tbl_name = '1Table' if fWhichTblStm else '0Table'
    if not ole.exists(tbl_name):
        tbl_name = '0Table' if ole.exists('0Table') else '1Table'
    tbl = ole.openstream(tbl_name).read()
    clx = tbl[fcClx:fcClx + lcbClx]
    # locate Pcdt (0x02)
    i = 0
    while i < len(clx) and clx[i] == 0x01:
        cb = struct.unpack_from('<H', clx, i + 1)[0]
        i += 3 + cb
    assert clx[i] == 0x02, 'no Pcdt found'
    lcb = struct.unpack_from('<I', clx, i + 1)[0]
    plc = clx[i + 5:i + 5 + lcb]
    n = (len(plc) - 4) // 12
    cps = [struct.unpack_from('<I', plc, k * 4)[0] for k in range(n + 1)]
    out = []
    for k in range(n):
        off = (n + 1) * 4 + k * 8
        fc = struct.unpack_from('<I', plc, off + 2)[0]
        cpstart, cpend = cps[k], cps[k + 1]
        ln = cpend - cpstart
        if fc & 0x40000000:
            realfc = (fc & 0x3FFFFFFF) // 2
            raw = wd[realfc:realfc + ln]
            try:
                out.append(raw.decode('cp1252', 'ignore'))
            except Exception:
                out.append(raw.decode('latin-1', 'ignore'))
        else:
            realfc = fc & 0x3FFFFFFF
            raw = wd[realfc:realfc + ln * 2]
            out.append(raw.decode('utf-16-le', 'ignore'))
    text = ''.join(out)
    # normalise control chars
    rep = {'\r': '\n', '\x07': '\t', '\x0b': '\n', '\x0c': '\n', '\x1e': '-', '\x13': '', '\x14': '', '\x15': ''}
    for a, b in rep.items():
        text = text.replace(a, b)
    text = text.replace('\x01', '[OBJ]').replace('\x02', '').replace('\x08', '')
    return text, dict(nFib=nFib, fcMin=fcMin, fcMac=fcMac, ccpText=ccpText, tbl=tbl_name, pieces=n)

if __name__ == '__main__':
    t, meta = extract_doc(sys.argv[1])
    print('META:', meta, file=sys.stderr)
    sys.stdout.reconfigure(encoding='utf-8')
    print(t)
