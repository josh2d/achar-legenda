#!/usr/bin/env python3
"""Gera o executável do processo do Achar Legenda.

Copia o interpretador Python embutido (pythonw.exe) para
``python/AcharLegenda.exe`` trocando os recursos do PE (ícone e
informações de versão) para o Gerenciador de Tarefas do Windows
mostrar "Achar Legenda" (aba Processos usa o FileDescription; a aba
Detalhes usa o nome do arquivo), em vez de "Python"/pythonw.exe.

Só biblioteca padrão: lê a árvore de recursos (.rsrc), descarta os
ícones do Python, injeta a logo do app e um VS_VERSION_INFO novo,
mantém os demais recursos (ex.: manifesto) e regrava a seção .rsrc
no lugar (a nova é menor que a original; se não couber, falha).
A licença do Python continua em python/LICENSE.txt no payload e o
LegalCopyright original é preservado nas informações de versão.

Uso:
  make_process_exe.py --source pythonw.exe --icon icon.ico \
      --out AcharLegenda.exe --version 1.2.2
  make_process_exe.py --inspect AcharLegenda.exe
"""
import argparse
import json
import struct
import sys

RT_ICON = 3
RT_GROUP_ICON = 14
RT_VERSION = 16
LANG = 1033  # en-US, mesmo idioma dos recursos originais


# --------------------------------------------------------------- PE ----
class PE:
    def __init__(self, data):
        self.data = bytearray(data)
        if data[:2] != b"MZ":
            raise ValueError("não é um executável PE (sem MZ)")
        self.pe = struct.unpack_from("<I", data, 0x3C)[0]
        if data[self.pe:self.pe + 4] != b"PE\0\0":
            raise ValueError("assinatura PE não encontrada")
        self.nsec = struct.unpack_from("<H", data, self.pe + 6)[0]
        self.opt_size = struct.unpack_from("<H", data, self.pe + 20)[0]
        self.magic = struct.unpack_from("<H", data, self.pe + 24)[0]
        if self.magic != 0x20B:
            raise ValueError("esperado PE32+ (x86-64)")
        # Data directories: recurso é o índice 2.
        self.dd = self.pe + 24 + 112
        self.rsrc_rva, self.rsrc_size = struct.unpack_from(
            "<II", data, self.dd + 2 * 8)
        self.sections = []
        for i in range(self.nsec):
            o = self.pe + 24 + self.opt_size + i * 40
            name = bytes(data[o:o + 8]).rstrip(b"\0").decode("ascii", "replace")
            vsize, va, raw_size, raw_ptr = struct.unpack_from(
                "<IIII", data, o + 8)
            self.sections.append({
                "name": name, "vsize": vsize, "va": va,
                "raw_size": raw_size, "raw_ptr": raw_ptr, "hdr": o})
        self.rsrc = next(s for s in self.sections
                         if s["va"] <= self.rsrc_rva
                         < s["va"] + max(s["vsize"], s["raw_size"]))

    def rva_to_off(self, rva):
        for s in self.sections:
            if s["va"] <= rva < s["va"] + max(s["vsize"], s["raw_size"]):
                return s["raw_ptr"] + (rva - s["va"])
        raise ValueError("RVA fora das seções: %#x" % rva)

    def resources(self):
        """{(tipo, id, idioma): (codepage, bytes)}"""
        base = self.rva_to_off(self.rsrc_rva)
        out = {}

        def walk(dir_off, path):
            named, ids = struct.unpack_from(
                "<HH", self.data, base + dir_off + 12)
            for i in range(named + ids):
                name, val = struct.unpack_from(
                    "<II", self.data, base + dir_off + 16 + i * 8)
                if name & 0x80000000:
                    raise ValueError("recurso com nome não suportado")
                if val & 0x80000000:
                    walk(val & 0x7FFFFFFF, path + [name])
                else:
                    rva, size, cp, _ = struct.unpack_from(
                        "<IIII", self.data, base + val)
                    off = self.rva_to_off(rva)
                    out[tuple(path + [name])] = (
                        cp, bytes(self.data[off:off + size]))

        walk(0, [])
        return out

    def write_resources(self, resources):
        """Regrava a seção .rsrc com a nova árvore de recursos."""
        # Árvore tipo -> id -> idioma -> (codepage, dados)
        tree = {}
        for (rtype, rid, lang), (cp, blob) in resources.items():
            tree.setdefault(rtype, {}).setdefault(rid, {})[lang] = (cp, blob)

        # Reserva diretórios (pré-ordem) e entradas de dados.
        dir_offsets = {}
        data_entries = []  # (chave, offset da entrada)
        cursor = 0

        def reserve(node, path):
            nonlocal cursor
            dir_offsets[path] = cursor
            cursor += 16 + 8 * len(node)
            for key in sorted(node):
                child = node[key]
                if isinstance(child, dict):
                    reserve(child, path + (key,))
                else:
                    data_entries.append((path + (key,), cursor))
                    cursor += 16

        reserve(tree, ())
        blob_offsets = {}
        for key, _entry_off in data_entries:
            cursor = (cursor + 7) & ~7
            blob_offsets[key] = cursor
            cursor += len(resources[key][1])
        total = cursor
        if total > self.rsrc["raw_size"]:
            raise ValueError(
                "nova .rsrc (%d bytes) não cabe na seção original "
                "(%d bytes)" % (total, self.rsrc["raw_size"]))

        buf = bytearray(total)

        def emit(node, path):
            off = dir_offsets[path]
            # Características/data/versões zerados; só contagens.
            struct.pack_into("<HH", buf, off + 12, 0, len(node))
            for i, key in enumerate(sorted(node)):
                child = node[key]
                if isinstance(child, dict):
                    val = 0x80000000 | dir_offsets[path + (key,)]
                    emit(child, path + (key,))
                else:
                    entry_off = dict(data_entries)[path + (key,)]
                    val = entry_off
                    cp, blob = child
                    struct.pack_into(
                        "<IIII", buf, entry_off,
                        self.rsrc["va"] + blob_offsets[path + (key,)],
                        len(blob), cp, 0)
                    start = blob_offsets[path + (key,)]
                    buf[start:start + len(blob)] = blob
                struct.pack_into("<II", buf, off + 16 + i * 8, key, val)

        emit(tree, ())
        start = self.rsrc["raw_ptr"]
        self.data[start:start + self.rsrc["raw_size"]] = (
            buf + b"\0" * (self.rsrc["raw_size"] - len(buf)))
        # Tamanhos novos + checksum zerado (executável não assinado).
        struct.pack_into("<I", self.data, self.rsrc["hdr"] + 8, total)
        struct.pack_into("<II", self.data, self.dd + 2 * 8,
                         self.rsrc["va"], total)
        struct.pack_into("<I", self.data, self.pe + 24 + 64, 0)
        return total


# --------------------------------------------------- VS_VERSION_INFO ----
def _pad4(buf):
    while len(buf) % 4:
        buf += b"\0"
    return buf


def _node(key, value, children=(), value_type=1, value_len=None):
    buf = bytearray()
    buf += struct.pack("<HHH", 0,
                       len(value) // 2 if value_len is None else value_len,
                       value_type)
    buf += key.encode("utf-16-le") + b"\0\0"
    _pad4(buf)
    buf += value
    for child in children:
        _pad4(buf)
        buf += child
    struct.pack_into("<H", buf, 0, len(buf))
    return bytes(buf)


def _string(key, value):
    return _node(key, value.encode("utf-16-le") + b"\0\0")


def version_info(version, strings, file_type=1):
    parts = [int(p) for p in version.split(".")] + [0, 0, 0, 0]
    major, minor, patch, build = parts[:4]
    fixed = struct.pack(
        "<13I",
        0xFEEF04BD,          # dwSignature
        0x00010000,          # dwStrucVersion
        (major << 16) | minor, (patch << 16) | build,
        (major << 16) | minor, (patch << 16) | build,
        0x3F, 0,             # dwFileFlagsMask / dwFileFlags
        0x00040004,          # dwFileOS: Windows NT/Win32
        file_type, 0, 0, 0)  # dwFileType/subtype/data
    table = _node("040904B0",
                  b"", [_string(k, v) for k, v in strings],
                  value_len=0)
    string_file_info = _node("StringFileInfo", b"", [table], value_len=0)
    var = _node("Translation", struct.pack("<HH", 0x0409, 0x04B0),
                value_type=0, value_len=4)
    var_file_info = _node("VarFileInfo", b"", [var], value_len=0)
    return _node("VS_VERSION_INFO", fixed,
                 [string_file_info, var_file_info],
                 value_type=0, value_len=len(fixed))


def parse_version_info(blob):
    """Extrai strings e versão fixa de um VS_VERSION_INFO."""
    strings = {}
    fixed = {}

    def read_node(off, end):
        length, value_len, vtype = struct.unpack_from("<HHH", blob, off)
        if length == 0:
            return
        node_end = min(off + length, end)
        pos = off + 6
        key_end = blob.index(b"\0\0", pos)
        # Chave em UTF-16: o terminador precisa cair em fronteira par.
        while (key_end - pos) % 2:
            key_end = blob.index(b"\0\0", key_end + 1)
        key = blob[pos:key_end].decode("utf-16-le")
        pos = key_end + 2
        pos += (-pos) % 4
        if key == "VS_VERSION_INFO":
            vals = struct.unpack_from("<13I", blob, pos)
            fixed["file_version"] = "%d.%d.%d.%d" % (
                vals[2] >> 16, vals[2] & 0xFFFF,
                vals[3] >> 16, vals[3] & 0xFFFF)
            fixed["product_version"] = "%d.%d.%d.%d" % (
                vals[4] >> 16, vals[4] & 0xFFFF,
                vals[5] >> 16, vals[5] & 0xFFFF)
            fixed["file_type"] = vals[9]
            pos += value_len
        elif value_len and vtype == 1 and key not in (
                "StringFileInfo", "VarFileInfo"):
            raw = blob[pos:pos + value_len * 2]
            strings[key] = raw.decode("utf-16-le").rstrip("\0")
            pos += value_len * 2
        elif value_len:
            pos += value_len * (2 if vtype == 1 else 1)
        pos += (-pos) % 4
        while pos + 6 <= node_end:
            child_len = struct.unpack_from("<H", blob, pos)[0]
            if child_len == 0:
                break
            read_node(pos, node_end)
            pos += child_len
            pos += (-pos) % 4

    read_node(0, len(blob))
    return {"strings": strings, "fixed": fixed}


# ---------------------------------------------------------------- ico ----
def read_ico(path):
    data = open(path, "rb").read()
    reserved, typ, count = struct.unpack_from("<HHH", data, 0)
    if reserved != 0 or typ != 1 or count == 0:
        raise ValueError("arquivo .ico inválido: %s" % path)
    images = []
    for i in range(count):
        w, h, colors, res, planes, bits, size, off = struct.unpack_from(
            "<BBBBHHII", data, 6 + i * 16)
        images.append({
            "width": w, "height": h, "colors": colors, "reserved": res,
            "planes": planes, "bits": bits,
            "data": data[off:off + size]})
    return images


def icon_group(images, first_id=1):
    out = bytearray(struct.pack("<HHH", 0, 1, len(images)))
    for i, img in enumerate(images):
        out += struct.pack(
            "<BBBBHHIH", img["width"], img["height"], img["colors"],
            img["reserved"], img["planes"], img["bits"],
            len(img["data"]), first_id + i)
    return bytes(out)


# -------------------------------------------------------------- ações ----
def make_process_exe(source, icon_path, out_path, version):
    pe = PE(open(source, "rb").read())
    resources = pe.resources()
    # Preserva o aviso de copyright do Python embutido.
    copyright_text = "Python Software Foundation"
    for (rtype, _rid, _lang), (_cp, blob) in resources.items():
        if rtype == RT_VERSION:
            old = parse_version_info(blob)["strings"]
            copyright_text = old.get("LegalCopyright", copyright_text)
    resources = {k: v for k, v in resources.items()
                 if k[0] not in (RT_ICON, RT_GROUP_ICON, RT_VERSION)}
    images = read_ico(icon_path)
    for i, img in enumerate(images):
        resources[(RT_ICON, 1 + i, LANG)] = (0, img["data"])
    resources[(RT_GROUP_ICON, 1, LANG)] = (0, icon_group(images))
    resources[(RT_VERSION, 1, LANG)] = (0, version_info(version, [
        ("CompanyName", "josh2d"),
        ("FileDescription", "Achar Legenda"),
        ("FileVersion", version),
        ("InternalName", "AcharLegenda"),
        ("LegalCopyright", copyright_text),
        ("OriginalFilename", "AcharLegenda.exe"),
        ("ProductName", "Achar Legenda"),
        ("ProductVersion", version),
    ]))
    total = pe.write_resources(resources)
    with open(out_path, "wb") as f:
        f.write(pe.data)
    return total


def inspect(path):
    pe = PE(open(path, "rb").read())
    resources = pe.resources()
    info = {"file": path, "resources": []}
    for (rtype, rid, lang), (_cp, blob) in sorted(resources.items()):
        entry = {"type": rtype, "id": rid, "lang": lang, "size": len(blob)}
        if rtype == RT_VERSION:
            entry.update(parse_version_info(blob))
        if rtype == RT_GROUP_ICON:
            _r, _t, count = struct.unpack_from("<HHH", blob, 0)
            entry["icon_count"] = count
            entry["icon_sizes"] = [
                (blob[6 + i * 14] or 256) for i in range(count)]
        info["resources"].append(entry)
    return info


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", help="pythonw.exe embutido de origem")
    parser.add_argument("--icon", help="logo .ico do app")
    parser.add_argument("--out", help="executável do processo de saída")
    parser.add_argument("--version", default="1.2.2")
    parser.add_argument("--inspect", metavar="EXE",
                        help="mostra os recursos de um PE em JSON")
    args = parser.parse_args(argv)
    if args.inspect:
        print(json.dumps(inspect(args.inspect), ensure_ascii=False,
                         indent=2))
        return 0
    if not (args.source and args.icon and args.out):
        parser.error("--source, --icon e --out são obrigatórios")
    total = make_process_exe(args.source, args.icon, args.out,
                             args.version)
    print("processo do app: %s (recursos: %d bytes)" % (args.out, total))
    return 0


if __name__ == "__main__":
    sys.exit(main())
