import io
import os
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import legendas_core as core


class ParseTest(unittest.TestCase):
    def test_filme(self):
        p = core.parse_filename("Dune.Part.Two.2024.1080p.WEB-DL.x264-FLUX.mkv")
        self.assertEqual(p["title"], "Dune Part Two")
        self.assertEqual(p["year"], 2024)
        self.assertIsNone(p["season"])
        self.assertIn("1080p", p["tokens"])
        self.assertIn("web-dl", p["tokens"])
        self.assertEqual(p["group"], "FLUX")

    def test_episodio_sxxexx(self):
        p = core.parse_filename("Breaking.Bad.S01E02.720p.BluRay.x264-REWARD.mkv")
        self.assertEqual(p["title"], "Breaking Bad")
        self.assertEqual((p["season"], p["episode"]), (1, 2))

    def test_episodio_1x02(self):
        p = core.parse_filename("The Office 2x05 HDTV x264-LOL.avi")
        self.assertEqual(p["title"], "The Office")
        self.assertEqual((p["season"], p["episode"]), (2, 5))

    def test_acentos_e_espacos(self):
        p = core.parse_filename("Cidade de Deus (2002) 1080p BluRay.mkv")
        self.assertEqual(p["title"], "Cidade de Deus")
        self.assertEqual(p["year"], 2002)


class HashTest(unittest.TestCase):
    def test_moviehash(self):
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(b"\x01" * 200000)
            path = f.name
        try:
            h, size = core.moviehash(path)
            self.assertEqual(size, 200000)
            self.assertEqual(len(h), 16)
            int(h, 16)
        finally:
            os.unlink(path)


class ScoreTest(unittest.TestCase):
    def test_release_e_idioma(self):
        parsed = core.parse_filename(
            "Dune.Part.Two.2024.1080p.WEB-DL.x264-FLUX.mkv")
        bom = {"source": "X", "lang": "pt-BR",
               "release": "Dune.Part.Two.2024.1080p.WEB-DL.x264-FLUX.srt",
               "year": 2024, "downloads": 1000}
        ruim = {"source": "X", "lang": "en",
                "release": "Dune.Part.Two.2024.480p.HDTV.srt",
                "year": 2024, "downloads": 99999}
        self.assertGreater(core.score_result(bom, parsed, "pt-BR"),
                           core.score_result(ruim, parsed, "pt-BR"))


def make_zip(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in entries:
            zf.writestr(name, data)
    return buf.getvalue()


SRT = b"1\n00:00:01,000 --> 00:00:02,000\nOla\n"


class ExtractTest(unittest.TestCase):
    def test_zip_simples(self):
        ext, data, _ = core.extract_subtitle(make_zip([("a.srt", SRT)]))
        self.assertEqual(ext, ".srt")
        self.assertIn(b"-->", data)

    def test_season_pack_episodio_certo(self):
        data = make_zip([("Serie.S01E01.srt", b"ep1 " + SRT),
                         ("Serie.S01E02.srt", b"ep2 " + SRT),
                         ("Serie.S01E03.srt", b"ep3 " + SRT)])
        ext, content, name = core.extract_subtitle(data, 1, 2)
        self.assertIn("S01E02", name)
        self.assertTrue(content.startswith(b"ep2"))

    def test_rejeita_exe_e_traversal(self):
        data = make_zip([("../evil.srt", SRT), ("virus.exe", b"MZ"),
                         ("ok/legenda.srt", SRT)])
        ext, content, name = core.extract_subtitle(data)
        self.assertEqual(name, "ok/legenda.srt")

    def test_so_exe_falha(self):
        with self.assertRaises(core.SourceError):
            core.extract_subtitle(make_zip([("virus.exe", b"MZ")]))

    def test_gzip(self):
        import gzip
        ext, data, _ = core.extract_subtitle(gzip.compress(SRT))
        self.assertEqual(ext, ".srt")


class NormalizeUrlTest(unittest.TestCase):
    def test_espaco_literal_subtitlecat(self):
        # Caso real do Carlos (Sunny Dancer, Subtitle Cat).
        url = ("https://www.subtitlecat.com/subs/1773/"
               "Sunny.Dancer.2026.720p.WEBRip.x264.AAC-"
               "[YTS.GG - YTS.BZ]-pt-BR.srt")
        out = core.normalize_url(url)
        self.assertNotIn(" ", out)
        self.assertIn("[YTS.GG%20-%20YTS.BZ]", out)
        self.assertTrue(out.endswith("-pt-BR.srt"))

    def test_acento_e_controle(self):
        out = core.normalize_url(
            "https://exemplo.com/AÇÃO\tfilme.srt")
        self.assertEqual(
            out, "https://exemplo.com/A%C3%87%C3%83O%09filme.srt")

    def test_sem_dupla_codificacao(self):
        url = "https://exemplo.com/a%20b/%C3%A7.srt"
        self.assertEqual(core.normalize_url(url), url)

    def test_query_e_fragmento(self):
        out = core.normalize_url(
            "https://exemplo.com/busca?q=Sunny Dancer&ano=2026#parte 1")
        self.assertEqual(
            out,
            "https://exemplo.com/busca?q=Sunny%20Dancer&ano=2026"
            "#parte%201")

    def test_parenteses_preservados(self):
        url = ("https://exemplo.com/Dune Part Two (2024).srt")
        out = core.normalize_url(url)
        self.assertIn("(2024)", out)
        self.assertNotIn(" ", out)


class RegistryTest(unittest.TestCase):
    def test_comando(self):
        entries = core.registry_entries(
            r"C:\Users\Carlos\AppData\Local\BuscadorDeLegendas\python\pythonw.exe",
            r"C:\Users\Carlos\AppData\Local\BuscadorDeLegendas\app\app.py",
            r"C:\Users\Carlos\AppData\Local\BuscadorDeLegendas\app\icon.ico")
        commands = [v for k, n, v in entries if k.endswith("\\command")]
        self.assertEqual(len(commands), len(core.VIDEO_EXTS))
        for cmd in commands:
            self.assertTrue(cmd.endswith('"%1"'))
            self.assertIn("--gui", cmd)
            self.assertIn("pythonw.exe", cmd)
        labels = [v for k, n, v in entries if n == "" and
                  not k.endswith("\\command")]
        self.assertTrue(all(v == "Achar legenda" for v in labels))



# ------------------------------------------------- legenda embutida MKV --
def _ebml_id_bytes(value):
    return value.to_bytes((value.bit_length() + 7) // 8, "big")


def _ebml_size_bytes(size):
    if size is None:
        return b"\xff"  # tamanho desconhecido (1 byte)
    for length in range(1, 9):
        if size < (1 << (7 * length)) - 1:
            return (size | (1 << (7 * length))).to_bytes(length, "big")
    raise ValueError(size)


def _elem(elem_id, payload):
    return _ebml_id_bytes(elem_id) + _ebml_size_bytes(len(payload)) \
        + payload


def _uint_elem(elem_id, value):
    data = value.to_bytes(max(1, (value.bit_length() + 7) // 8),
                          "big") if value else b"\x00"
    return _elem(elem_id, data)


def _str_elem(elem_id, text):
    return _elem(elem_id, text.encode("utf-8"))


def _block(track, rel_ts, frame, duration=None):
    import struct as _struct
    data = bytes([0x80 | track]) + _struct.pack(">h", rel_ts) \
        + b"\x00" + frame
    if duration is None:
        return _elem(0xA3, data)  # SimpleBlock
    group = _elem(0xA1, data) + _uint_elem(0x9B, duration)
    return _elem(0xA0, group)     # BlockGroup com BlockDuration


def _make_mkv(tracks, clusters, scale=1000000, unknown_segment=False,
              unknown_cluster=False):
    """Monta um MKV mínimo válido.

    tracks: lista de dicts (number, type, codec, language, name,
    forced, default, compression). clusters: lista de
    (timestamp, [elementos de bloco já montados]).
    """
    track_entries = b""
    for t in tracks:
        entry = _uint_elem(0xD7, t["number"]) \
            + _uint_elem(0x83, t.get("type", 17)) \
            + _str_elem(0x86, t["codec"])
        if t.get("language"):
            entry += _str_elem(0x22B59C, t["language"])
        if t.get("language_bcp47"):
            entry += _str_elem(0x22B59D, t["language_bcp47"])
        if t.get("name"):
            entry += _str_elem(0x536E, t["name"])
        if t.get("forced"):
            entry += _uint_elem(0x55AA, 1)
        if t.get("hearing_impaired"):
            entry += _uint_elem(0x55AB, 1)
        if t.get("default"):
            entry += _uint_elem(0x88, 1)
        if t.get("codec_private"):
            entry += _elem(0x63A2, t["codec_private"])
        if t.get("compression") is not None:
            comp = _elem(0x5034, _uint_elem(0x4254, t["compression"]))
            encoding = _uint_elem(0x5031, 0) + _uint_elem(0x5032, 1) \
                + comp
            entry += _elem(0x6D80, _elem(0x6240, encoding))
        track_entries += _elem(0xAE, entry)
    info = _elem(0x1549A966, _uint_elem(0x2AD7B1, scale))
    tracks_elem = _elem(0x1654AE6B, track_entries)
    cluster_elems = b""
    for ts, blocks in clusters:
        payload = _uint_elem(0xE7, ts) + b"".join(blocks)
        if unknown_cluster:
            cluster_elems += _ebml_id_bytes(0x1F43B675) \
                + _ebml_size_bytes(None) + payload
        else:
            cluster_elems += _elem(0x1F43B675, payload)
    segment_payload = info + tracks_elem + cluster_elems
    if unknown_segment:
        segment = _ebml_id_bytes(0x18538067) \
            + _ebml_size_bytes(None) + segment_payload
    else:
        segment = _elem(0x18538067, segment_payload)
    ebml_head = _elem(0x1A45DFA3, _uint_elem(0x4286, 1)
                      + _str_elem(0x4282, "matroska"))
    return ebml_head + segment


class MkvExtractTest(unittest.TestCase):
    def _extract(self, data, name="Filme Ação (2024).mkv"):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, name)
            with open(path, "wb") as f:
                f.write(data)
            return core.extract_embedded_subtitle(path)

    def test_utf8_pt_e_en_escolhe_pt(self):
        data = _make_mkv(
            [{"number": 1, "type": 1, "codec": "V_MPEG4/ISO/AVC"},
             {"number": 2, "codec": "S_TEXT/UTF8", "language": "eng"},
             {"number": 3, "codec": "S_TEXT/UTF8", "language": "por",
              "name": "Português (Brasil)"}],
            [(0, [_block(2, 1000, b"Hello", duration=2000),
                  _block(3, 1000, "Olá, ação!".encode(),
                         duration=2000),
                  _block(3, 4000, "Segunda fala.".encode(),
                         duration=2500)])])
        result = self._extract(data)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["cues"], 2)
        self.assertIn("00:00:01,000 --> 00:00:03,000", result["text"])
        self.assertIn("Olá, ação!", result["text"])
        self.assertIn("00:00:04,000 --> 00:00:06,500", result["text"])
        self.assertNotIn("Hello", result["text"])

    def test_ass_vira_srt_sem_tags(self):
        frame = (b"0,0,Default,,0,0,0,,"
                 b"{\\pos(10,10)}Fala ASS\\Nsegunda linha")
        data = _make_mkv(
            [{"number": 2, "codec": "S_TEXT/ASS", "language": "por"}],
            [(0, [_block(2, 1000, frame, duration=2000)])])
        result = self._extract(data)
        self.assertEqual(result["status"], "ok")
        self.assertIn("Fala ASS\nsegunda linha", result["text"])
        self.assertNotIn("pos(", result["text"])

    def test_sem_pt_e_sem_legenda(self):
        en = _make_mkv(
            [{"number": 2, "codec": "S_TEXT/UTF8", "language": "eng"}],
            [(0, [_block(2, 0, b"Hello", duration=1000)])])
        self.assertEqual(self._extract(en)["status"], "sem-pt")
        none = _make_mkv(
            [{"number": 1, "type": 1, "codec": "V_MPEG4/ISO/AVC"}],
            [(0, [])])
        self.assertEqual(self._extract(none)["status"],
                         "sem-legenda")

    def test_pgs_e_imagem(self):
        data = _make_mkv(
            [{"number": 2, "codec": "S_HDMV/PGS", "language": "por"}],
            [(0, [_block(2, 0, b"\x00\x01\x02", duration=1000)])])
        self.assertEqual(self._extract(data)["status"], "imagem")

    def test_comprimida_zlib_blockgroup_e_escala(self):
        import zlib
        frame = zlib.compress("Fala comprimida.".encode())
        # Escala 500000 ns = 0,5 ms por unidade: 2000 un. = 1 s.
        data = _make_mkv(
            [{"number": 2, "codec": "S_TEXT/UTF8", "language": "por",
              "compression": 0}],
            [(0, [_block(2, 2000, frame, duration=4000)])],
            scale=500000)
        result = self._extract(data)
        self.assertEqual(result["status"], "ok")
        self.assertIn("Fala comprimida.", result["text"])
        self.assertIn("00:00:01,000 --> 00:00:03,000", result["text"])

    def test_forcada_perde_para_completa(self):
        data = _make_mkv(
            [{"number": 2, "codec": "S_TEXT/UTF8", "language": "por",
              "name": "Português (forçada)", "forced": True},
             {"number": 3, "codec": "S_TEXT/UTF8",
              "language_bcp47": "pt-BR", "name": "Português"}],
            [(0, [_block(2, 0, b"So placas.", duration=1000),
                  _block(3, 0, "Fala completa.".encode(),
                         duration=1000)])])
        result = self._extract(data)
        self.assertEqual(result["track"]["number"], 3)
        self.assertIn("Fala completa.", result["text"])

    def test_segment_e_cluster_desconhecidos_e_lacing(self):
        # SimpleBlock com lacing Xiph: 2 frames no mesmo bloco.
        import struct as _struct
        f1, f2 = b"Primeira.", "Segunda.".encode()
        payload = bytes([1, len(f1)]) + f1 + f2
        block = _elem(0xA3, bytes([0x82])
                      + _struct.pack(">h", 1000) + bytes([0x02])
                      + payload)
        data = _make_mkv(
            [{"number": 2, "codec": "S_TEXT/UTF8", "language": "por"}],
            [(0, [block])], unknown_segment=True,
            unknown_cluster=True)
        result = self._extract(data)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["cues"], 2)
        self.assertIn("Primeira.", result["text"])
        self.assertIn("Segunda.", result["text"])

    def test_arquivo_invalido_erro_simples(self):
        with self.assertRaises(core.MkvExtractError):
            self._extract(b"isto nao e um mkv de verdade")

    def test_registro_extrair_so_mkv(self):
        entries = core.extract_registry_entries(
            "pythonw.exe", "app.py", "icon.ico")
        keys = [e[0] for e in entries]
        self.assertTrue(all(".mkv" in k for k in keys))
        self.assertFalse(any(".mp4" in k for k in keys))
        labels = [e[2] for e in entries if e[1] == ""]
        self.assertIn("Extrair legenda embutida", labels)
        commands = [e[2] for e in entries
                    if e[0].endswith("command")]
        self.assertEqual(len(commands), 1)
        self.assertIn("--extrair", commands[0])
        self.assertEqual(core.launch_mode(["--extrair", "x.mkv"]),
                         ("extrair", "x.mkv"))


if __name__ == "__main__":
    unittest.main(verbosity=2)


class SubmenuLabelTest(unittest.TestCase):
    def test_rotulo_estrelas_fonte_e_ampersand(self):
        label = core.submenu_label({
            "source": "Subtitle Cat", "score": 200, "match_level": 2,
            "release": "Sunny.Dancer.2026.720p.[A & B].srt"})
        self.assertTrue(label.startswith("★★★ Subtitle Cat — "))
        self.assertIn("A && B", label)
        self.assertNotIn(" & ", label.replace(" && ", ""))

    def test_rotulo_truncado(self):
        label = core.submenu_label({
            "source": "OpenSubtitles", "score": 10,
            "release": "X" * 200})
        self.assertLessEqual(len(label), core.SUBMENU_LABEL_MAX)
        self.assertTrue(label.endswith("…"))
        self.assertTrue(label.startswith("★ "))


class SubmenuCacheTest(unittest.TestCase):
    def test_nome_cache_estavel_e_por_video(self):
        a = core.submenu_cache_filename(r"C:\Filmes\Ação (2024).mkv")
        b = core.submenu_cache_filename(r"C:\Filmes\Ação (2024).mkv")
        c = core.submenu_cache_filename(r"C:\Filmes\Outro.mkv")
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)
        self.assertTrue(a.startswith("submenu-%s-" %
                                     core.SUBMENU_CACHE_VERSION))
        self.assertTrue(a.endswith(".json"))

    def test_payload_ttl_e_top10(self):
        results = [{"source": "S%d" % i, "lang": "pt-BR",
                    "release": "rel-%d" % i, "score": 200 - i,
                    "download": {"kind": "url", "url": "https://x/%d" % i}}
                   for i in range(15)]
        payload = core.build_submenu_payload(
            "video.mkv", "pt-BR", results, now=1000.0)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(len(payload["items"]), 10)
        self.assertIn("label", payload["items"][0])
        self.assertTrue(core.submenu_cache_fresh(payload, now=1000.0))
        self.assertTrue(core.submenu_cache_fresh(
            payload, now=1000.0 + core.SUBMENU_CACHE_TTL - 1))
        self.assertFalse(core.submenu_cache_fresh(
            payload, now=1000.0 + core.SUBMENU_CACHE_TTL + 1))

    def test_payload_vazio(self):
        payload = core.build_submenu_payload("v.mkv", "pt-BR", [])
        self.assertEqual(payload["status"], "empty")
        self.assertEqual(payload["items"], [])

    def test_helper_grava_e_reusa_cache(self):
        calls = []

        def fake_search(parsed, lang, config, video_path=None, log=None,
                        parallel=False, overall_timeout=17):
            calls.append((parsed["title"], parallel))
            if log:
                log("Fonte X: 1 legenda(s).")
            return ([{"source": "Fonte X", "lang": lang,
                      "release": "Filme.2024.1080p.srt", "score": 190,
                      "download": {"kind": "url",
                                   "url": "https://exemplo.com/a.srt"}}],
                    {})

        with tempfile.TemporaryDirectory() as folder:
            video = os.path.join(folder, "Filme.2024.1080p.mkv")
            payload, from_cache, _ = core.submenu_search(
                video, cache_dir=folder, search_fn=fake_search)
            self.assertFalse(from_cache)
            self.assertEqual(payload["status"], "ok")
            self.assertEqual(len(payload["items"]), 1)
            payload2, from_cache2, elapsed2 = core.submenu_search(
                video, cache_dir=folder, search_fn=fake_search)
            self.assertTrue(from_cache2)
            self.assertLess(elapsed2, 1)
            self.assertEqual(len(calls), 1)  # segunda vez: só cache
            self.assertTrue(calls[0][1])  # helper busca em paralelo

    def test_helper_erro_vira_status_error(self):
        def boom(*args, **kwargs):
            raise RuntimeError("rede caiu")
        with tempfile.TemporaryDirectory() as folder:
            payload, from_cache, _ = core.submenu_search(
                os.path.join(folder, "Filme.2024.mkv"),
                cache_dir=folder, search_fn=boom)
            self.assertEqual(payload["status"], "error")
            self.assertEqual(payload["items"], [])


class SubmenuRegistryTest(unittest.TestCase):
    def test_entradas_submenu(self):
        dll = (r"C:\Users\Carlos\AppData\Local\BuscadorDeLegendas\app"
               r"\AcharLegendaMenu-1.2.8.dll")
        entries = core.submenu_registry_entries(dll)
        by_key = {(k, n): v for k, n, v in entries}
        inproc = ("Software\\Classes\\CLSID\\%s\\InprocServer32"
                  % core.MENU_CLSID)
        self.assertEqual(by_key[(inproc, "")], dll)
        self.assertEqual(by_key[(inproc, "ThreadingModel")], "Apartment")
        handlers = [v for k, n, v in entries
                    if "ContextMenuHandlers" in k]
        self.assertEqual(len(handlers), len(core.VIDEO_EXTS))
        self.assertTrue(all(v == core.MENU_CLSID for v in handlers))

    def test_dll_versionada(self):
        self.assertIn(core.VERSION, core.MENU_DLL_NAME)
        self.assertTrue(core.MENU_DLL_NAME.endswith(".dll"))


class AcharLegendaNomeTest(unittest.TestCase):
    def test_nome_e_versao(self):
        self.assertEqual(core.APP_NAME, "Achar Legenda")
        self.assertEqual(core.MENU_LABEL, "Achar legenda")
        self.assertEqual(core.VERSION, "1.3.7")
        self.assertEqual(core.MENU_DLL_NAME, "AcharLegendaMenu-1.3.7.dll")
        # Mesmo CLSID de antes: migracao sem duplicar item.
        self.assertEqual(core.MENU_CLSID,
                         "{7B3F2A91-4C6D-4E8A-9F21-5A8C3D6E1B47}")

    def test_registro_sem_nome_antigo(self):
        dll = r"C:\App\AcharLegendaMenu-1.3.1.dll"
        entries = core.submenu_registry_entries(dll)
        values = [v for _k, _n, v in entries]
        keys = [k for k, _n, _v in entries]
        self.assertIn("Achar Legenda", values)
        self.assertNotIn("Buscador de Legendas", values)
        self.assertTrue(all("ContextMenuHandlers\\AcharLegenda" in k
                            for k in keys if "ContextMenuHandlers" in k))
        simple = core.registry_entries("pythonw.exe", "app.py",
                                       "icon.ico")
        labels = [v for k, n, v in simple
                  if n == "" and not k.endswith("\\command")]
        self.assertTrue(labels)
        self.assertTrue(all(v == "Achar legenda" for v in labels))

    def test_migracao_remove_chaves_antigas(self):
        paths = core.old_menu_registry_paths()
        self.assertEqual(len(paths), 2 * len(core.VIDEO_EXTS))
        self.assertTrue(any("ContextMenuHandlers\\BuscadorDeLegendas" in p
                            for p in paths))
        self.assertTrue(any("\\shell\\BuscadorDeLegendas" in p
                            for p in paths))
        self.assertFalse(any("AcharLegenda" in p for p in paths))


class LaunchModeTest(unittest.TestCase):
    def test_sem_argumentos_instala_e_fecha(self):
        self.assertEqual(core.launch_mode([]), ("install-close", None))

    def test_gui_e_video_ficam_abertos(self):
        self.assertEqual(core.launch_mode(["--gui"]), ("gui", None))
        self.assertEqual(core.launch_mode(["--gui", r"C:\Filme.mkv"]),
                         ("gui", r"C:\Filme.mkv"))
        self.assertEqual(core.launch_mode([r"C:\Filme.mkv"]),
                         ("gui", r"C:\Filme.mkv"))
        self.assertEqual(core.launch_mode(["--demo"]), ("gui", None))


class LogoTest(unittest.TestCase):
    def test_ico_multirresolucao_e_png(self):
        app_dir = os.path.join(os.path.dirname(__file__), "..", "app")
        with open(os.path.join(app_dir, "icon.ico"), "rb") as f:
            header = f.read(6)
        self.assertEqual(header[:4], b"\x00\x00\x01\x00")
        count = int.from_bytes(header[4:6], "little")
        self.assertGreaterEqual(count, 6)
        with open(os.path.join(app_dir, "icon.png"), "rb") as f:
            png = f.read(24)
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
        width = int.from_bytes(png[16:20], "big")
        height = int.from_bytes(png[20:24], "big")
        self.assertEqual((width, height), (256, 256))


CARLOS_EXAMPLE = ("Linda.Linda.Linda.2005.1080p.BluRay.x264.AAC5.1-"
                  "[YTS.GG - YTS.BZ].mkv")


class LiteralSearchTest(unittest.TestCase):
    def test_consultas_do_exemplo_do_carlos(self):
        parsed = core.parse_filename(CARLOS_EXAMPLE)
        self.assertEqual(parsed["title"], "Linda Linda Linda")
        self.assertEqual(parsed["year"], 2005)
        self.assertEqual(parsed["edition_tokens"],
                         ["1080p", "BluRay", "x264", "AAC5.1",
                          "YTS.GG", "YTS.BZ"])
        queries = core.literal_queries(parsed)
        self.assertEqual([q[0] for q in queries],
                         ["literal", "literal-espacos", "edicao"])
        self.assertEqual(
            queries[0][1],
            "Linda.Linda.Linda.2005.1080p.BluRay.x264.AAC5.1-"
            "[YTS.GG - YTS.BZ]")
        self.assertEqual(
            queries[1][1],
            "Linda Linda Linda 2005 1080p BluRay x264 AAC5.1-"
            "[YTS GG - YTS BZ]")
        self.assertEqual(
            queries[2][1],
            "Linda Linda Linda 2005 1080p BluRay x264 AAC5.1 "
            "YTS.GG YTS.BZ")
        self.assertEqual(core.title_query(parsed),
                         "Linda Linda Linda 2005")

    def test_arquivo_so_com_nome_busca_so_nome(self):
        for name in ("Linda Linda Linda.mkv", "Filme.mkv"):
            parsed = core.parse_filename(name)
            queries = core.literal_queries(parsed)
            self.assertEqual(len(queries), 1)
            self.assertEqual(queries[0][1], parsed["stem"])

    def test_igual_com_pontos_espacos_e_colchetes(self):
        parsed = core.parse_filename(CARLOS_EXAMPLE)
        for release in (
                "Linda.Linda.Linda.2005.1080p.BluRay.x264.AAC5.1-"
                "[YTS.GG - YTS.BZ]-pt-BR.srt",
                "Linda Linda Linda 2005 1080p BluRay x264 AAC5.1 "
                "[YTS GG - YTS BZ].srt",
                "linda.linda.linda.2005.1080p.bluray.x264.aac5.1."
                "yts.gg.yts.bz.eng.srt"):
            match = core.release_match(
                {"release": release, "file_name": release}, parsed)
            self.assertTrue(match["exact"], release)
            self.assertEqual(match["level"], 3)
            self.assertEqual(match["label"], "✔ igual ao seu arquivo")

    def test_qualidade_e_fonte_diferentes_pontuam_menos(self):
        parsed = core.parse_filename(CARLOS_EXAMPLE)

        def result(release):
            return {"source": "X", "lang": "pt-BR", "release": release,
                    "file_name": release, "year": 2005, "downloads": 0}

        igual = result("Linda.Linda.Linda.2005.1080p.BluRay.x264."
                       "AAC5.1-[YTS.GG - YTS.BZ].srt")
        parecida = result("Linda.Linda.Linda.2005.720p.BluRay.x264."
                          "AAC5.1-[YTS.GG - YTS.BZ].srt")
        outra_fonte = result("Linda.Linda.Linda.2005.1080p.WEBRip."
                             "x264.AAC-[YTS.MX].srt")
        scores = [core.score_result(r, parsed, "pt-BR")
                  for r in (igual, parecida, outra_fonte)]
        self.assertGreater(scores[0], scores[1])
        self.assertGreater(scores[1], scores[2])
        self.assertFalse(core.release_match(parecida, parsed)["exact"])
        self.assertTrue(core.release_match(parecida, parsed)
                        ["mismatch"]["quality"])
        self.assertTrue(core.release_match(outra_fonte, parsed)
                        ["mismatch"]["source"])

    def test_relevancia_descarta_outro_filme(self):
        parsed = core.parse_filename(CARLOS_EXAMPLE)
        paheli = {"source": "OpenSubtitles", "release": "Paheli (2005) revisada.srt",
                  "file_name": "Paheli (2005) revisada.srt",
                  "title": "Paheli", "year": 2005}
        outra_linda = {"source": "Subtitle Cat",
                       "release": "Chicken.For.Linda.2023.1080p.WEBRip.x264.AAC-[YTS.MX]",
                       "file_name": "", "title": "", "year": 2023}
        certa = {"source": "Subtitle Cat",
                 "release": "Linda.Linda.Linda.2005.1080p.WEBRip.x264.AAC-[YTS.MX]",
                 "file_name": "", "title": "", "year": 2005}
        self.assertFalse(core._result_relevant(paheli, parsed, "literal"))
        self.assertFalse(core._result_relevant(paheli, parsed, "titulo"))
        self.assertFalse(core._result_relevant(outra_linda, parsed,
                                               "literal"))
        self.assertTrue(core._result_relevant(certa, parsed, "literal"))

    def _fake_jobs(self, literal_results, title_results):
        def make(results):
            return lambda: [dict(r) for r in results]
        return [
            ("X|literal|q", "Fonte X", "literal", "q",
             "igual ao nome do arquivo", make(literal_results)),
            ("X|titulo|q", "Fonte X", "titulo", "q", "título + ano",
             make(title_results)),
        ]

    def _result(self, release, downloads=0):
        return {"source": "Fonte X", "lang": "pt-BR",
                "release": release, "file_name": release,
                "year": 2005, "downloads": downloads,
                "download": {"kind": "url", "url": "https://x/" + release}}

    def test_ordenacao_igual_parecida_outra_e_log(self):
        parsed = core.parse_filename(CARLOS_EXAMPLE)
        igual = self._result(
            "Linda.Linda.Linda.2005.1080p.BluRay.x264.AAC5.1-"
            "[YTS.GG - YTS.BZ].srt")
        parecida = self._result(
            "Linda.Linda.Linda.2005.720p.BluRay.x264.AAC5.1-"
            "[YTS.GG - YTS.BZ].srt", downloads=999999)
        outra = self._result(
            "Linda.Linda.Linda.2005.JAPANESE.720p.WEBRip.x264-"
            "Mkvking.com.srt", downloads=999999)
        original = core._search_jobs
        core._search_jobs = lambda *a, **k: self._fake_jobs(
            [outra, parecida], [igual, dict(parecida)])
        try:
            logs = []
            ordered, _errors = core.search_all(
                parsed, "pt-BR", log=logs.append, parallel=True)
        finally:
            core._search_jobs = original
        self.assertEqual([r["release"] for r in ordered],
                         [igual["release"], parecida["release"],
                          outra["release"]])
        self.assertTrue(ordered[0]["exact_match"])
        # A parecida veio das duas buscas, mas aparece uma vez só.
        self.assertEqual(len(ordered[1]["found_by"]), 2)
        self.assertTrue(any("Buscando igual ao nome do arquivo: "
                            "Linda.Linda.Linda.2005.1080p" in line
                            for line in logs))
        self.assertTrue(any("igualzinha ao seu arquivo" in line
                            for line in logs))

    def test_sem_igual_mostra_outras_com_aviso(self):
        parsed = core.parse_filename(CARLOS_EXAMPLE)
        outra = self._result(
            "Linda.Linda.Linda.2005.1080p.WEBRip.x264.AAC-[YTS.MX].srt")
        original = core._search_jobs
        core._search_jobs = lambda *a, **k: self._fake_jobs([], [outra])
        try:
            logs = []
            ordered, _errors = core.search_all(
                parsed, "pt-BR", log=logs.append, parallel=True)
        finally:
            core._search_jobs = original
        self.assertEqual(len(ordered), 1)
        self.assertFalse(ordered[0]["exact_match"])
        self.assertIn(
            "Não achei uma igualzinha ao seu arquivo; mostrando as "
            "outras legendas de Linda Linda Linda (2005).", logs)

    def test_rotulo_submenu_igual_em_destaque(self):
        label = core.submenu_label({
            "source": "Subtitle Cat", "exact_match": True,
            "match_level": 3,
            "release": "Linda.Linda.Linda.2005.1080p.BluRay.srt"})
        self.assertTrue(label.startswith(
            "✔ igual ao seu arquivo ★★★ Subtitle Cat — "))

    def test_cache_versionado_nao_reusa_v120(self):
        video = "C:\\Filmes\\" + CARLOS_EXAMPLE
        name = core.submenu_cache_filename(video)
        self.assertTrue(name.startswith("submenu-v17-"))
        old_key = ("%s|pt-BR" % video).encode("utf-8")
        old_name = "submenu-%016x.json" % core._fnv1a64(old_key)
        self.assertNotEqual(name, old_name)
        calls = []

        def fake_search(parsed, lang, config, video_path=None, log=None,
                        parallel=False, overall_timeout=17):
            calls.append(1)
            return [], {}

        with tempfile.TemporaryDirectory() as folder:
            cache_path = core.submenu_cache_path(folder, video)
            payload = core.build_submenu_payload(video, "pt-BR", [])
            payload["version"] = "1.2.0"  # cache da versão antiga
            core.write_submenu_cache(cache_path, payload)
            _payload, from_cache, _elapsed = core.submenu_search(
                video, cache_dir=folder, search_fn=fake_search)
            self.assertFalse(from_cache)
            self.assertEqual(len(calls), 1)


class ProcessExeTest(unittest.TestCase):
    """v1.3.0: sem interpretador remendado (gatilho de antivírus).

    O Defender bloqueou o download da v1.2.8 como "Cavalo de
    Tróia" (falso positivo). O processo volta a ser o pythonw.exe
    original, intacto; no Gerenciador de Tarefas aparece "Python"
    (Carlos aceitou). A atualização apaga a cópia remendada antiga.
    """

    def test_processo_e_pythonw_original(self):
        self.assertEqual(core.PROCESS_EXE_NAME, "pythonw.exe")
        self.assertEqual(core.LEGACY_PROCESS_EXE_NAME, "AcharLegenda.exe")
        install = r"C:\Users\Carlos\AppData\Local\BuscadorDeLegendas"
        self.assertEqual(
            core.process_exe_path(install),
            os.path.join(install, "python", "pythonw.exe"))

    def test_limpeza_tira_remendado_e_preserva_config(self):
        with tempfile.TemporaryDirectory() as install:
            py = os.path.join(install, "python")
            venv = os.path.join(py, "Lib", "venv", "scripts", "nt")
            app = os.path.join(install, "app")
            for folder in (venv, app):
                os.makedirs(folder)
            legacy = [
                os.path.join(py, "AcharLegenda.exe"),
                os.path.join(py, "python.exe"),
                os.path.join(venv, "python.exe"),
                os.path.join(venv, "pythonw.exe"),
                os.path.join(app, "AcharLegendaMenu-1.2.9.dll.antigo-123"),
                os.path.join(py, "pythonw.exe.antigo-456"),
            ]
            keep = [
                os.path.join(py, "pythonw.exe"),
                os.path.join(py, "LICENSE.txt"),
                os.path.join(app, "config.json"),
                os.path.join(app, "app.py"),
            ]
            for path in legacy + keep:
                open(path, "w").close()
            removed = core.cleanup_legacy_files(install)
            self.assertEqual(sorted(removed), sorted(legacy))
            for path in legacy:
                self.assertFalse(os.path.exists(path), path)
            for path in keep:
                self.assertTrue(os.path.exists(path), path)
            # Rodar de novo não quebra nem apaga o que ficou.
            self.assertEqual(core.cleanup_legacy_files(install), [])

    def test_payload_sem_executavel_remendado(self):
        # Depois do build, o payload não pode ter a cópia remendada
        # nem o python.exe de console; o pythonw vai intacto.
        root = os.path.join(os.path.dirname(__file__), "..")
        payload_py = os.path.join(root, "build", "payload", "python")
        if not os.path.isdir(payload_py):
            self.skipTest("payload do build não presente")
        self.assertFalse(os.path.exists(
            os.path.join(payload_py, "AcharLegenda.exe")))
        self.assertFalse(os.path.exists(
            os.path.join(payload_py, "python.exe")))
        self.assertTrue(os.path.isfile(
            os.path.join(payload_py, "pythonw.exe")))


class ImpressaoDigitalTest(unittest.TestCase):
    """v1.2.6: busca pela impressão digital (hash OpenSubtitles)."""

    def _arquivo(self, folder, name, size, first_word=None):
        path = os.path.join(folder, name)
        with open(path, "wb") as f:
            if first_word is not None:
                f.write(first_word.to_bytes(8, "little"))
            f.truncate(size)
        return path

    def test_vetor_conhecido_zeros_e_breakdance(self):
        with tempfile.TemporaryDirectory() as folder:
            # 128KiB de zeros: hash = só o tamanho.
            zeros = self._arquivo(folder, "zeros.mkv", 131072)
            self.assertEqual(core.moviehash(zeros),
                             ("0000000000020000", 131072))
            # Vetor oficial breakdance.avi (12.909.756 bytes ->
            # 8e245d9679d31e12): arquivo esparso com a primeira
            # palavra ajustada tem que dar o mesmo hash.
            size, alvo = 12909756, 0x8E245D9679D31E12
            path = self._arquivo(folder, "breakdance.avi", size,
                                 first_word=(alvo - size) % (1 << 64))
            self.assertEqual(core.moviehash(path),
                             ("8e245d9679d31e12", size))

    def test_pequeno_e_ilegivel_nao_quebram(self):
        with tempfile.TemporaryDirectory() as folder:
            pequeno = self._arquivo(folder, "pequeno.mkv", 1024)
            self.assertEqual(core.moviehash(pequeno), (None, 1024))
            self.assertEqual(
                core.moviehash(os.path.join(folder, "nao-existe.mkv")),
                (None, 0))
            self.assertEqual(core.moviehash(folder), (None, 0))

    def _jobs_hash_e_nome(self, hash_results, name_results):
        return [
            ("OS|hash|h", "OpenSubtitles", "hash", "h",
             "impressão digital do arquivo",
             lambda: [dict(r) for r in hash_results]),
            ("X|titulo|q", "Fonte X", "titulo", "q", "título + ano",
             lambda: [dict(r) for r in name_results]),
        ]

    def test_hash_no_topo_com_selo_e_outras_embaixo(self):
        # Arquivo renomeado: o nome não diz nada, mas o hash
        # reconhece. A do hash vem primeiro com selo; as outras
        # continuam listadas; a mesma legenda vinda pelo nome não
        # duplica (fica a do hash).
        with tempfile.TemporaryDirectory() as folder:
            video = self._arquivo(folder, "filme.mkv", 262144,
                                  first_word=12345)
            parsed = core.parse_filename("Linda.Linda.Linda.2005."
                                         "1080p.BluRay.mkv")
            do_hash = {"source": "OpenSubtitles", "lang": "pt-BR",
                       "release": "Release.Qualquer.2005.srt",
                       "file_name": "Release.Qualquer.2005.srt",
                       "year": 2005, "downloads": 10,
                       "subtitle_id": "999", "hash_match": True,
                       "download": {"kind": "url",
                                    "url": "https://x/hash.srt"}}
            # A mesma legenda (mesmo ID) achada pelo nome, com o
            # nome de release que a busca por título devolve.
            mesma_pelo_nome = dict(
                do_hash, hash_match=False, downloads=50,
                release="Linda.Linda.Linda.2005.1080p.BluRay.srt",
                file_name="Linda.Linda.Linda.2005.1080p.BluRay.srt")
            outra = {"source": "Fonte X", "lang": "pt-BR",
                     "release": "Linda.Linda.Linda.2005.1080p."
                                "BluRay.srt",
                     "file_name": "Linda.Linda.Linda.2005.1080p."
                                  "BluRay.srt",
                     "year": 2005, "downloads": 999999,
                     "download": {"kind": "url",
                                  "url": "https://x/outra.srt"}}
            original = core._search_jobs
            core._search_jobs = lambda *a, **k: self._jobs_hash_e_nome(
                [do_hash], [mesma_pelo_nome, outra])
            try:
                logs = []
                ordered, _ = core.search_all(
                    parsed, "pt-BR", video_path=video,
                    log=logs.append, parallel=True)
            finally:
                core._search_jobs = original
            self.assertEqual(len(ordered), 2)
            self.assertTrue(ordered[0]["hash_match"])
            self.assertTrue(ordered[0]["exact_match"])
            self.assertEqual(ordered[0]["match_label"],
                             "✔ igual ao seu arquivo")
            self.assertIn("impressão digital do arquivo",
                          ordered[0]["found_by"])
            self.assertIn("título + ano", ordered[0]["found_by"])
            self.assertFalse(ordered[1].get("hash_match"))
            self.assertTrue(any("reconheceu este arquivo" in linha
                                for linha in logs))
            label = core.submenu_label(ordered[0])
            self.assertTrue(label.startswith(
                "✔ igual ao seu arquivo ★★★ OpenSubtitles — "))

    def test_hash_nao_reconhecido_busca_pelo_nome(self):
        with tempfile.TemporaryDirectory() as folder:
            video = self._arquivo(folder, "filme.mkv", 262144,
                                  first_word=999)
            parsed = core.parse_filename("Filme.2024.1080p.mkv")
            outra = {"source": "Fonte X", "lang": "pt-BR",
                     "release": "Filme.2024.1080p.srt",
                     "file_name": "Filme.2024.1080p.srt",
                     "year": 2024, "downloads": 1,
                     "download": {"kind": "url",
                                  "url": "https://x/a.srt"}}
            original = core._search_jobs
            core._search_jobs = lambda *a, **k: self._jobs_hash_e_nome(
                [], [outra])
            try:
                logs = []
                ordered, _ = core.search_all(
                    parsed, "pt-BR", video_path=video,
                    log=logs.append, parallel=True)
            finally:
                core._search_jobs = original
            self.assertEqual(len(ordered), 1)
            self.assertIn(
                "Impressão digital: o OpenSubtitles não reconheceu "
                "este arquivo; buscando pelo nome.", logs)

    def test_arquivo_pequeno_log_simples(self):
        with tempfile.TemporaryDirectory() as folder:
            video = self._arquivo(folder, "filme.mkv", 1024)
            parsed = core.parse_filename("Filme.2024.mkv")
            original = core._search_jobs
            core._search_jobs = lambda *a, **k: []
            try:
                logs = []
                core.search_all(parsed, "pt-BR", video_path=video,
                                log=logs.append)
            finally:
                core._search_jobs = original
            self.assertIn(
                "Arquivo pequeno demais para a impressão digital; "
                "buscando pelo nome.", logs)

    def test_api_oficial_usa_moviehash_match_only(self):
        capturado = {}

        def fake_http_json(url, headers=None, timeout=25):
            capturado["url"] = url
            return {"data": [
                {"attributes": {
                    "release": "Filme.2024.1080p.srt",
                    "moviehash_match": True, "download_count": 5,
                    "files": [{"file_id": 42,
                               "file_name": "Filme.2024.1080p.srt"}],
                    "feature_details": {"title": "Filme",
                                        "year": 2024}}},
                {"attributes": {
                    "release": "Outra.srt", "moviehash_match": False,
                    "files": [{"file_id": 43, "file_name": "Outra.srt"}],
                    "feature_details": {}}}]}

        original = core.http_json
        core.http_json = fake_http_json
        try:
            parsed = core.parse_filename("Filme.2024.mkv")
            out = core.search_opensubtitles_api(
                parsed, "pt-BR", "chave", movie_hash="0123456789abcdef")
        finally:
            core.http_json = original
        self.assertIn("moviehash=0123456789abcdef", capturado["url"])
        self.assertIn("moviehash_match=only", capturado["url"])
        self.assertEqual(len(out), 1)
        self.assertTrue(out[0]["hash_match"])
        self.assertEqual(out[0]["subtitle_id"], "42")

    def test_legado_hash_url_e_marcacao(self):
        capturado = {}

        def fake_http_json(url, headers=None, timeout=25):
            capturado["url"] = url
            return [{"IDSubtitleFile": "7", "SubFileName": "F.srt",
                     "MovieName": "Filme", "MovieYear": "2024",
                     "SubDownloadLink": "https://x/f.zip",
                     "MatchedBy": "moviehash"}]

        original = core.http_json
        core.http_json = fake_http_json
        try:
            out = core.search_opensubtitles_hash_legacy(
                "pt-BR", "0123456789abcdef", 262144)
        finally:
            core.http_json = original
        self.assertIn("moviehash-0123456789abcdef", capturado["url"])
        self.assertIn("moviebytesize-262144", capturado["url"])
        self.assertIn("sublanguageid-pob", capturado["url"])
        self.assertTrue(out[0]["hash_match"])



class PastaTemporadaTest(unittest.TestCase):
    """v1.2.8: botão direito na pasta baixa a temporada de uma vez."""

    def _make_tree(self, root):
        season1 = os.path.join(root, "Temporada 1")
        season2 = os.path.join(root, "Temporada 2")
        os.makedirs(season1)
        os.makedirs(season2)
        names = [
            (season1, "Breaking.Bad.S01E01.720p.BluRay.x264-REWARD.mkv"),
            (season1, "Breaking.Bad.S01E02.720p.BluRay.x264-REWARD.mkv"),
            (season1, "Breaking.Bad.S01E10.720p.BluRay.x264-REWARD.mkv"),
            (season2, "Breaking.Bad.S02E01.720p.BluRay.x264-REWARD.mp4"),
            (root, "leiame.txt"),
            (root, "capa.jpg"),
        ]
        for folder, name in names:
            with open(os.path.join(folder, name), "wb") as f:
                f.write(b"x" * 1024)
        # E02 já tem legenda ao lado: vem desmarcado.
        with open(os.path.join(
                season1,
                "Breaking.Bad.S01E02.720p.BluRay.x264-REWARD.srt"),
                "w", encoding="utf-8") as f:
            f.write("1\n00:00:01,000 --> 00:00:02,000\nOi\n")
        return season1

    def test_varredura_subpastas_e_marcados(self):
        with tempfile.TemporaryDirectory() as root:
            self._make_tree(root)
            scan = core.scan_folder(root)
            rels = [i["rel"] for i in scan["items"]]
            self.assertEqual(scan["total"], 4)
            self.assertFalse(scan["truncated"])
            # Ordem natural: E02 antes de E10; subpastas incluídas.
            self.assertIn("S01E01", rels[0])
            self.assertIn("S01E02", rels[1])
            self.assertIn("S01E10", rels[2])
            self.assertIn("S02E01", rels[3])
            by_rel = {i["rel"]: i for i in scan["items"]}
            e02 = [i for i in scan["items"] if "S01E02" in i["rel"]][0]
            e01 = [i for i in scan["items"] if "S01E01" in i["rel"]][0]
            self.assertTrue(e02["has_subtitle"])
            self.assertFalse(e02["selected"])  # já tem: desmarcado
            self.assertFalse(e01["has_subtitle"])
            self.assertTrue(e01["selected"])  # sem legenda: marcado
            self.assertEqual(len(by_rel), 4)

    def test_limite_de_videos(self):
        with tempfile.TemporaryDirectory() as root:
            for n in range(5):
                with open(os.path.join(root, "Filme.%d.mkv" % n),
                          "wb") as f:
                    f.write(b"x")
            scan = core.scan_folder(root, limit=3)
            self.assertEqual(scan["total"], 5)
            self.assertEqual(len(scan["items"]), 3)
            self.assertTrue(scan["truncated"])

    def test_pasta_vazia_e_inexistente(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(core.scan_folder(root)["items"], [])
        self.assertEqual(
            core.scan_folder(os.path.join(root, "nao-existe"))["total"], 0)

    def test_registro_da_pasta(self):
        entries = core.folder_registry_entries(
            r"C:\App\python\AcharLegenda.exe", r"C:\App\app\app.py",
            r"C:\App\app\icon.ico")
        by_key = {(k, n): v for k, n, v in entries}
        base = r"Software\Classes\Directory\shell\AcharLegenda"
        self.assertEqual(by_key[(base, "")], "Achar legenda")
        self.assertIn("icon.ico", by_key[(base, "Icon")])
        self.assertTrue(by_key[(base + r"\command", "")]
                        .endswith('--pasta "%1"'))
        bg = r"Software\Classes\Directory\Background\shell\AcharLegenda"
        self.assertTrue(by_key[(bg + r"\command", "")]
                        .endswith('--pasta "%V"'))
        # Sem nome antigo e sem admin: só HKCU\Software\Classes.
        self.assertTrue(all(k.startswith("Software\\Classes\\Directory")
                            for k, _n, _v in entries))

    def test_launch_mode_pasta(self):
        self.assertEqual(core.launch_mode(["--pasta", r"C:\Series\BB"]),
                         ("pasta", r"C:\Series\BB"))
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(core.launch_mode([root]), ("pasta", root))

    def test_melhor_legenda_tenta_proxima_se_falhar(self):
        with tempfile.TemporaryDirectory() as root:
            video = os.path.join(root, "Filme.2024.1080p.mkv")
            with open(video, "wb") as f:
                f.write(b"x" * 2048)

            def fake_search(parsed, lang, config, video_path=None,
                            log=None, parallel=False,
                            overall_timeout=17):
                return ([{"source": "A", "release": "a",
                          "download": {"kind": "url", "url": "x"}},
                         {"source": "B", "release": "b",
                          "download": {"kind": "url", "url": "y"}}], {})

            def fake_download(result, config=None):
                if result["source"] == "A":
                    raise core.SourceError("caiu")
                return (".srt",
                        b"1\n00:00:01,000 --> 00:00:02,000\nOi\n",
                        "b.srt")

            out = core.download_best_subtitle(
                video, search_fn=fake_search,
                download_fn=fake_download)
            self.assertTrue(out["ok"])
            self.assertEqual(out["source"], "B")
            self.assertEqual(out["timestamps"], 1)
            self.assertTrue(os.path.isfile(
                os.path.join(root, "Filme.2024.1080p.srt")))

    def test_sem_legenda_motivo_simples(self):
        with tempfile.TemporaryDirectory() as root:
            video = os.path.join(root, "Filme.2024.mkv")
            with open(video, "wb") as f:
                f.write(b"x")
            out = core.download_best_subtitle(
                video,
                search_fn=lambda *a, **k: ([], {}))
            self.assertFalse(out["ok"])
            self.assertIn("não achei legenda em português",
                          out["motivo"])

    def test_lote_falha_isolada_e_resumo(self):
        videos = ["a.mkv", "b.mkv", "c.mkv"]
        progress = []

        def fake_one(video, config=None, lang="pt-BR", log=None):
            if video == "b.mkv":
                raise RuntimeError("rede caiu")
            if video == "c.mkv":
                return {"ok": False, "video": video,
                        "motivo": "não achei legenda em português "
                                  "para este vídeo"}
            return {"ok": True, "video": video, "dest": "a.srt"}

        summary = core.run_batch(
            videos, download_one=fake_one,
            progress=lambda cur, total, video, result:
                progress.append((cur, total, video, result is None)))
        self.assertEqual(len(summary["baixadas"]), 1)
        self.assertEqual(len(summary["sem"]), 2)
        self.assertEqual(
            summary["text"],
            "Baixei 1 legenda, 2 ficaram sem legenda.")
        # Progresso chamado antes e depois de cada vídeo.
        self.assertEqual(len(progress), 6)
        self.assertEqual(progress[0], (1, 3, "a.mkv", True))
        self.assertEqual(progress[-1], (3, 3, "c.mkv", False))

    def test_resumo_tudo_baixado(self):
        summary = core.run_batch(
            ["a.mkv", "b.mkv"],
            download_one=lambda video, config=None, lang="pt-BR",
            log=None: {"ok": True, "video": video, "dest": "x.srt"})
        self.assertEqual(summary["text"],
                         "Baixei 2 legendas, não ficou nenhum sem. ✔")


class V128PrintDoCarlosTest(unittest.TestCase):
    """v1.2.8: "S01 E01" com espaço (print do Carlos) + rótulos."""

    PRINT = ("STREET FIGHTER - S01 E01 - The Adventure Begins "
             "(480p - BluRay).mkv")

    def test_nome_exato_do_print(self):
        p = core.parse_filename(self.PRINT)
        self.assertEqual(p["title"], "STREET FIGHTER")
        self.assertEqual((p["season"], p["episode"]), (1, 1))
        self.assertEqual(p["episode_title"], "The Adventure Begins")
        self.assertEqual(p["edition_tokens"], ["480p", "BluRay"])
        self.assertEqual(core.title_query(p), "STREET FIGHTER S01E01")
        kinds = [k for k, _q, _l in core.literal_queries(p)]
        self.assertIn("literal", kinds)
        self.assertIn("edicao", kinds)

    def test_formas_de_episodio(self):
        casos = [
            ("Serie S01E01.mkv", (1, 1)),
            ("Serie S01 E01.mkv", (1, 1)),
            ("Serie S01.E02.mkv", (1, 2)),
            ("Serie S01-E03.mkv", (1, 3)),
            ("Serie S01_E04.mkv", (1, 4)),
            ("Serie 1x05.mkv", (1, 5)),
            ("Serie Season 1 Episode 6.mkv", (1, 6)),
            ("Série Temporada 1 Episódio 7.mkv", (1, 7)),
            ("Serie Temporada 2 Episodio 8.mkv", (2, 8)),
            ("Serie.Temporada.3.Episodio.9.720p.WEB-DL.mkv", (3, 9)),
        ]
        for name, esperado in casos:
            p = core.parse_filename(name)
            self.assertEqual((p["season"], p["episode"]), esperado, name)
            self.assertNotIn("480p", p["title"], name)
        # "-E03" é episódio, não grupo de release.
        self.assertIsNone(core.parse_filename("Serie S01-E03.mkv")["group"])
        # Resolução não é episódio; filme com ano continua filme.
        p = core.parse_filename("Filme 1920x1080 2024.mkv")
        self.assertIsNone(p["season"])
        self.assertEqual(p["year"], 2024)

    def test_cascata_mostra_pelo_nome(self):
        # Sem igualzinha pelo arquivo: as do título+episódio aparecem,
        # com a certa (nome do episódio batendo) no topo.
        parsed = core.parse_filename(self.PRINT)
        certa = {"source": "OpenSubtitles", "lang": "pt-BR",
                 "release": "Street Fighter TAS - 1x01 - "
                            "The Adventure Begins.srt",
                 "title": '"Street Fighter: The Animated Series" '
                          'The Adventure Begins',
                 "season": 1, "episode": 1, "downloads": 533,
                 "download": {"kind": "url", "url": "https://x/c.srt"}}
        outra_serie = {"source": "OpenSubtitles", "lang": "pt-BR",
                       "release": "Street Fighter Assassin's Fist "
                                  "Episode - Beginnings.srt",
                       "title": '"Street Fighter: Assassin\'s Fist" '
                                'Beginnings',
                       "season": 1, "episode": 1, "downloads": 4104,
                       "download": {"kind": "url",
                                    "url": "https://x/a.srt"}}
        self.assertTrue(core._result_relevant(certa, parsed, "titulo"))
        self.assertGreater(
            core.score_result(certa, parsed, "pt-BR"),
            core.score_result(outra_serie, parsed, "pt-BR"))

    def test_payload_vazio_erro_total_e_timeout(self):
        vazio = core.build_submenu_payload("v.mkv", "pt-BR", [], {})
        self.assertEqual(vazio["status"], "empty")
        parcial = core.SearchErrors({"Fonte X": "erro"})
        payload = core.build_submenu_payload("v.mkv", "pt-BR", [], parcial)
        self.assertEqual(payload["status"], "empty")
        total = core.SearchErrors({"Fonte X": "erro"})
        total.total_failure = True
        payload = core.build_submenu_payload("v.mkv", "pt-BR", [], total)
        self.assertEqual(payload["status"], "error")
        timeout = core.SearchErrors(
            {"Fonte X": "demorou demais para responder"})
        timeout.total_failure = True
        timeout.all_timeout = True
        payload = core.build_submenu_payload(
            "v.mkv", "pt-BR", [], timeout)
        self.assertEqual(payload["status"], "timeout")


class V129CacheErroEAvaliacaoTest(unittest.TestCase):
    """Print do Carlos: caixinha presa em "Não consegui buscar
    agora" enquanto a janela completa achava. Erro/timeout no
    cache não pode ser reaproveitado; vazio vale só 3 min."""

    VIDEO = ("STREET FIGHTER - S01 E01 - The Adventure Begins "
             "(480p - BluRay).mkv")

    def _fake_ok(self, calls):
        def fake(parsed, lang, config, video_path=None, log=None,
                 parallel=False, overall_timeout=25):
            calls.append(1)
            return ([{"source": "OpenSubtitles", "lang": lang,
                      "release": "Street Fighter TAS - 1x01 - The "
                                 "Adventure Begins.srt",
                      "download": {"kind": "url",
                                   "url": "https://x/sf.srt"}}], {})
        return fake

    def _plant(self, folder, status, age=0):
        import time as _time
        payload = core.build_submenu_payload(
            os.path.join(folder, self.VIDEO), "pt-BR", [],
            now=_time.time() - age)
        payload["status"] = status
        # expires_at generoso, como a v1.2.8 gravava (30 min):
        payload["expires_at"] = _time.time() + 1800
        path = core.submenu_cache_path(
            folder, os.path.join(folder, self.VIDEO))
        core.write_submenu_cache(path, payload)
        return payload

    def test_erro_e_timeout_nunca_sao_frescos(self):
        for status in ("error", "timeout"):
            payload = core.build_submenu_payload(
                "v.mkv", "pt-BR", [], now=1000.0)
            payload["status"] = status
            payload["expires_at"] = 1000.0 + 1800
            self.assertFalse(
                core.submenu_cache_fresh(payload, now=1001.0), status)

    def test_vazio_vale_tres_minutos(self):
        payload = core.build_submenu_payload(
            "v.mkv", "pt-BR", [], now=1000.0)
        self.assertEqual(payload["status"], "empty")
        self.assertTrue(core.submenu_cache_fresh(payload, now=1100.0))
        self.assertFalse(core.submenu_cache_fresh(
            payload, now=1000.0 + core.SUBMENU_CACHE_EMPTY_TTL + 1))

    def test_caixinha_se_recupera_do_erro_gravado(self):
        # Cenário do print: erro fresco gravado, abrir de novo
        # tem que buscar de novo e listar (não ficar preso).
        for status in ("error", "timeout"):
            with tempfile.TemporaryDirectory() as folder:
                self._plant(folder, status)
                calls = []
                payload, from_cache, _ = core.submenu_search(
                    os.path.join(folder, self.VIDEO),
                    cache_dir=folder, search_fn=self._fake_ok(calls))
                self.assertFalse(from_cache, status)
                self.assertEqual(len(calls), 1, status)
                self.assertEqual(payload["status"], "ok", status)
                self.assertIn("Street Fighter TAS",
                              payload["items"][0]["label"], status)

    def test_vazio_velho_busca_de_novo(self):
        with tempfile.TemporaryDirectory() as folder:
            self._plant(folder, "empty", age=600)
            calls = []
            payload, from_cache, _ = core.submenu_search(
                os.path.join(folder, self.VIDEO), cache_dir=folder,
                search_fn=self._fake_ok(calls))
            self.assertFalse(from_cache)
            self.assertEqual(payload["status"], "ok")

    def test_limpeza_na_atualizacao_preserva_config(self):
        with tempfile.TemporaryDirectory() as folder:
            cache = os.path.join(folder, "cache")
            os.makedirs(cache)
            for name in ("submenu-v10-abc.json",
                         "submenu-v12-def.json",
                         "submenu-v12-def.json.lock",
                         "submenu-v12-ghi.json.tmp-123"):
                open(os.path.join(cache, name), "w").close()
            config = os.path.join(folder, "config.json")
            with open(config, "w", encoding="utf-8") as f:
                f.write('{"opensubtitles_key": "chave-de-teste"}')
            removed = core.clear_submenu_cache(cache)
            self.assertEqual(removed, 4)
            self.assertEqual(os.listdir(cache), [])
            with open(config, encoding="utf-8") as f:
                self.assertIn("chave-de-teste", f.read())

    def test_lock_de_helper_morto_nao_prende(self):
        import time as _time
        with tempfile.TemporaryDirectory() as folder:
            video = os.path.join(folder, self.VIDEO)
            lock = core.submenu_cache_path(folder, video) + ".lock"
            open(lock, "w").close()
            old = _time.time() - 3600
            os.utime(lock, (old, old))
            calls = []
            payload, from_cache, elapsed = core.submenu_search(
                video, cache_dir=folder,
                search_fn=self._fake_ok(calls))
            self.assertEqual(payload["status"], "ok")
            self.assertLess(elapsed, 5)

    def test_avaliacao_no_rotulo(self):
        # OpenSubtitles avalia 0-10: 9.6 vira ★ 4,8.
        label = core.submenu_label({
            "source": "OpenSubtitles", "match_level": 2,
            "release": "Filme.2024.1080p.srt", "rating": 9.6})
        self.assertTrue(label.endswith("★ 4,8"), label)
        label = core.submenu_label({
            "source": "OpenSubtitles", "match_level": 3,
            "exact_match": True, "release": "Filme.srt",
            "rating": "10.0"})
        self.assertIn("✔ igual ao seu arquivo", label)
        self.assertTrue(label.endswith("★ 5,0"), label)

    def test_sem_avaliacao_nao_inventa_estrela(self):
        for rating in (None, 0, 0.0, "0.0", "", "abc"):
            label = core.submenu_label({
                "source": "Subtitle Cat", "match_level": 1,
                "release": "Filme.srt", "rating": rating})
            self.assertNotRegex(label, r"★ \d", repr(rating))
            self.assertIsNone(core.rating_value({"rating": rating}))

    def test_avaliacao_nao_e_cortada_no_rotulo_longo(self):
        label = core.submenu_label({
            "source": "OpenSubtitles", "match_level": 1,
            "release": "X" * 200, "rating": 8.7})
        self.assertLessEqual(len(label), core.SUBMENU_LABEL_MAX)
        self.assertTrue(label.endswith("★ 4,3"), label)

    def test_avaliacao_desempata_sem_passar_da_igual(self):
        parsed = core.parse_filename(
            "Filme.2024.1080p.BluRay.x264-GRUPO.mkv")
        base = {"source": "OpenSubtitles", "lang": "pt-BR",
                "release": "Filme.2024.1080p.BluRay.x264-OUTRO.srt",
                "year": 2024, "downloads": 100,
                "download": {"kind": "url", "url": "https://x/a"}}
        sem_nota = dict(base)
        bem_avaliada = dict(base, rating=10.0)
        self.assertGreater(
            core.score_result(bem_avaliada, parsed, "pt-BR"),
            core.score_result(sem_nota, parsed, "pt-BR"))
        igual = dict(base, rating=1.0,
                     release="Filme.2024.1080p.BluRay.x264-GRUPO.srt")
        self.assertGreater(
            core.score_result(igual, parsed, "pt-BR"),
            core.score_result(bem_avaliada, parsed, "pt-BR"))

    def test_download_tenta_de_novo_no_401(self):
        calls = []
        srt = b"1\n00:00:01,000 --> 00:00:02,000\nOla\n"

        def fake_get(url, headers=None, timeout=25):
            calls.append(url)
            if len(calls) == 1:
                raise core.SourceError(
                    "o site recusou o acesso (erro 401)")
            return (srt, url, {})

        original_get, original_sleep = core.http_get, core.time.sleep
        core.http_get = fake_get
        core.time.sleep = lambda _s: None
        try:
            ext, data, _ = core.download_result(
                {"download": {"kind": "url",
                              "url": "https://x/legenda.srt"}}, {})
        finally:
            core.http_get, core.time.sleep = original_get, original_sleep
        self.assertEqual(len(calls), 2)
        self.assertIn(b"-->", data)


class V131InglesNoFimTest(unittest.TestCase):
    """Janela completa PT-BR: inglês depois de todas as PT-BR."""

    def _r(self, lang, release, **kw):
        r = {"source": "OpenSubtitles", "lang": lang,
             "release": release,
             "download": {"kind": "url", "url": "https://x/%s" % release}}
        r.update(kw)
        return r

    def test_pt_antes_de_en_sempre(self):
        pt = [self._r("pt-BR", "Filme.pt1.srt"),
              self._r("pt-BR", "Filme.pt2.srt")]
        en = [self._r("en", "Filme.en1.srt", exact_match=True,
                      hash_match=True, match_level=3, rating=10.0),
              self._r("en", "Filme.en2.srt")]
        combined = core.combine_full_window_results(pt, en)
        self.assertEqual([r["lang"] for r in combined],
                         ["pt-BR", "pt-BR", "en", "en"])
        # Nem a igualzinha/hash em inglês passa na frente.
        self.assertTrue(combined[2].get("hash_match"))

    def test_dedup_e_teto(self):
        pt = [self._r("pt-BR", "Filme.%d.srt" % i) for i in range(40)]
        pt.append(self._r("pt-BR", "Filme.0.srt"))
        en = [self._r("en", "Filme.en%d.srt" % i) for i in range(40)]
        combined = core.combine_full_window_results(pt, en)
        self.assertLessEqual(len(combined),
                             core.FULL_WINDOW_MAX_TOTAL)
        langs = [r["lang"] for r in combined]
        self.assertEqual(langs, sorted(
            langs, key=lambda x: 0 if x == "pt-BR" else 1))

    def test_busca_janela_completa_paralela_e_log(self):
        parsed = core.parse_filename("Filme.2024.1080p.mkv")
        calls, logs = [], []

        def fake(parsed_, lang, config=None, video_path=None,
                 log=None, parallel=False, overall_timeout=25,
                 max_workers=16):
            calls.append(lang)
            if lang == "pt-BR":
                return [self._r("pt-BR", "Filme.pt.srt")], \
                    core.SearchErrors()
            return [self._r("en", "Filme.en.srt", exact_match=True)], \
                core.SearchErrors()

        results, _ = core.search_full_window(
            parsed, "pt-BR", {}, log=logs.append, search_fn=fake)
        self.assertEqual(sorted(calls), ["en", "pt-BR"])
        self.assertEqual([r["lang"] for r in results], ["pt-BR", "en"])
        self.assertTrue(any("1 em português e 1 em inglês" in m
                            for m in logs), logs)

    def test_falha_do_ingles_nao_esconde_pt(self):
        parsed = core.parse_filename("Filme.2024.1080p.mkv")
        logs = []

        def fake(parsed_, lang, config=None, video_path=None,
                 log=None, parallel=False, overall_timeout=25,
                 max_workers=16):
            if lang == "en":
                raise RuntimeError("site fora do ar")
            return [self._r("pt-BR", "Filme.pt.srt")], \
                core.SearchErrors()

        results, errors = core.search_full_window(
            parsed, "pt-BR", {}, log=logs.append, search_fn=fake)
        self.assertEqual([r["lang"] for r in results], ["pt-BR"])
        self.assertFalse(errors.total_failure)
        self.assertTrue(any("inglês" in m and "português" in m
                            for m in logs), logs)

    def test_outro_idioma_sem_forcar_ingles(self):
        parsed = core.parse_filename("Filme.2024.1080p.mkv")
        calls = []

        def fake(parsed_, lang, config=None, video_path=None,
                 log=None, parallel=False, overall_timeout=25,
                 max_workers=16):
            calls.append(lang)
            return [self._r(lang, "Filme.srt")], core.SearchErrors()

        for lang in ("en", "es", "pt-PT"):
            calls.clear()
            results, _ = core.search_full_window(
                parsed, lang, {}, search_fn=fake)
            self.assertEqual(calls, [lang])
            self.assertEqual([r["lang"] for r in results], [lang])

    def test_submenu_e_lote_sem_ingles(self):
        # Caixinha: helper busca só pt-BR e o payload não tem EN.
        calls = []

        def fake_search(parsed, lang, config=None, video_path=None,
                        log=None, parallel=False, overall_timeout=25):
            calls.append(lang)
            return [self._r("pt-BR", "Filme.pt.srt")], \
                core.SearchErrors()

        with tempfile.TemporaryDirectory() as folder:
            payload, _cache, _elapsed = core.submenu_search(
                os.path.join(folder, "Filme.2024.mkv"),
                cache_dir=folder, search_fn=fake_search)
        self.assertEqual(calls, ["pt-BR"])
        self.assertEqual(len(payload["items"]), 1)
        self.assertNotIn("English", str(payload["items"]))
        # Lote da pasta: baixa só em português.
        batch_langs = []

        def fake_one(video, config=None, lang="pt-BR", log=None):
            batch_langs.append(lang)
            return {"ok": True, "video": video}

        summary = core.run_batch(["a.mkv", "b.mkv"],
                                 download_one=fake_one)
        self.assertEqual(batch_langs, ["pt-BR", "pt-BR"])
        self.assertEqual(len(summary["baixadas"]), 2)


class V133FaixasEmbutidasTest(unittest.TestCase):
    """Print do Carlos: extrair juntinho do Achar legenda, com
    setinha para escolher a faixa embutida do MKV."""

    def _mkv_multi(self):
        return _make_mkv(
            [{"number": 1, "type": 1, "codec": "V_MPEG4/ISO/AVC"},
             {"number": 2, "codec": "S_TEXT/UTF8", "language": "eng",
              "name": "English"},
             {"number": 3, "codec": "S_TEXT/UTF8", "language": "por",
              "name": "Português (forçada)", "forced": True},
             {"number": 4, "codec": "S_TEXT/ASS",
              "language_bcp47": "pt-BR", "name": "Português (Brasil)"},
             {"number": 5, "codec": "S_TEXT/UTF8", "language": "por",
              "name": "Português SDH", "hearing_impaired": True},
             {"number": 6, "codec": "S_HDMV/PGS", "language": "por",
              "name": "Português PGS"}],
            [(0, [_block(2, 1000, b"Hello chosen.", duration=2000),
                  _block(3, 1000, "So placas.".encode(),
                         duration=2000),
                  _block(4, 1000,
                         b"0,0,Default,,0,0,0,,Fala completa ASS",
                         duration=2000),
                  _block(5, 1000, "[porta bate]".encode(),
                         duration=2000),
                  _block(6, 1000, b"\x00\x01", duration=2000)])])

    def _write(self, folder, data, name="Filme.mkv"):
        path = os.path.join(folder, name)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def test_lista_portugues_primeiro_com_rotulos(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self._write(folder, self._mkv_multi())
            items = core.embedded_track_items(path)
        labels = [i["label"] for i in items]
        self.assertEqual(labels[0],
                         "Português (Brasil) — Completa")
        self.assertIn("Português — SDH", labels)
        self.assertIn("Português — Forçada", labels)
        # Português (mesmo imagem) antes do inglês.
        self.assertLess(labels.index("Português — Forçada"),
                        labels.index("Inglês"))
        pgs = [i for i in items if i["codec"] == "S_HDMV/PGS"][0]
        self.assertTrue(pgs["image"])
        self.assertTrue(pgs["disabled"])
        self.assertFalse(pgs["extractable"])
        self.assertIn("imagem, não dá pra extrair como texto",
                      pgs["label"])
        en = [i for i in items if i["language"] == "eng"][0]
        self.assertFalse(en["disabled"])
        self.assertTrue(en["extractable"])

    def test_extrair_faixa_escolhida_nao_so_a_melhor(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self._write(folder, self._mkv_multi())
            en = core.extract_embedded_subtitle(path, track_number=2)
            forcada = core.extract_embedded_subtitle(
                path, track_number=3)
            imagem = core.extract_embedded_subtitle(
                path, track_number=6)
            with self.assertRaises(core.MkvExtractError):
                core.extract_embedded_subtitle(path, track_number=99)
        self.assertEqual(en["status"], "ok")
        self.assertIn("Hello chosen.", en["text"])
        self.assertEqual(en["track"]["number"], 2)
        self.assertIn("So placas.", forcada["text"])
        self.assertEqual(imagem["status"], "imagem")
        self.assertEqual(
            core.launch_mode(["--extrair-faixa", "x.mkv", "3"]),
            ("extrair-faixa", ("x.mkv", 3)))

    def test_sem_legenda_payload_vazio(self):
        data = _make_mkv(
            [{"number": 1, "type": 1, "codec": "V_MPEG4/ISO/AVC"}],
            [(0, [])])
        with tempfile.TemporaryDirectory() as folder:
            path = self._write(folder, data)
            payload, from_cache, _ = core.embedded_tracks_search(
                path, cache_dir=os.path.join(folder, "cache"))
        self.assertEqual(payload["status"], "empty")
        self.assertEqual(payload["items"], [])
        self.assertFalse(from_cache)

    def test_cache_faixas_invalida_quando_arquivo_muda(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self._write(folder, self._mkv_multi())
            cache_dir = os.path.join(folder, "cache")
            payload, from_cache, _ = core.embedded_tracks_search(
                path, cache_dir=cache_dir)
            self.assertEqual(payload["status"], "ok")
            self.assertEqual(len(payload["items"]), 5)
            self.assertFalse(from_cache)
            payload2, from_cache2, _ = core.embedded_tracks_search(
                path, cache_dir=cache_dir)
            self.assertTrue(from_cache2)
            self.assertTrue(core.embedded_cache_fresh(payload2, path))
            # Arquivo mudou (tamanho): cache não vale mais.
            with open(path, "ab") as f:
                f.write(b"\x00" * 64)
            self.assertFalse(core.embedded_cache_fresh(payload2, path))
            payload3, from_cache3, _ = core.embedded_tracks_search(
                path, cache_dir=cache_dir)
            self.assertFalse(from_cache3)
            self.assertTrue(core.embedded_cache_fresh(payload3, path))
            # Erro nunca é reaproveitado.
            erro = core.build_embedded_payload(
                path, [], status="error", error="x")
            self.assertFalse(core.embedded_cache_fresh(erro, path))
            # Limpeza ao atualizar tira os dois caches.
            core.write_submenu_cache(
                os.path.join(cache_dir, "submenu-v16-abc.json"),
                {"items": []})
            removed = core.clear_submenu_cache(cache_dir)
            # 4 nomes de cache das faixas (versões recentes) + 1 manual
            self.assertEqual(removed, 5)
            self.assertEqual(os.listdir(cache_dir), [])

    def test_nome_do_cache_faixas(self):
        name = core.embedded_cache_filename(r"C:\Filme.mkv")
        self.assertTrue(name.startswith("faixas-v17-"))
        self.assertTrue(name.endswith(".json"))
        self.assertEqual(core.SUBMENU_CACHE_VERSION, "v17")

    def test_migracao_remove_item_estatico_longe(self):
        # O código de instalação do submenu remove o item estático
        # da v1.3.2 (quem mostra agora é a DLL, juntinho) e o
        # status só é "submenu" completo sem ele.
        import inspect
        source = inspect.getsource(core.install_submenu)
        self.assertIn("remove_extract_menu()", source)
        self.assertNotIn("extract_registry_entries(", source)
        status_source = inspect.getsource(core.context_menu_status)
        self.assertIn("not extract_menu_installed()", status_source)
        # Modo simples (reserva) continua com o item estático só mkv.
        fallback_source = inspect.getsource(core.install_context_menu)
        self.assertIn("extract_registry_entries(", fallback_source)


class V136MkvGiganteTest(unittest.TestCase):
    """Print do Carlos: MKV de 11,9 GB (2160p) — a caixinha do
    Extrair dizia "Não consegui ler as legendas embutidas" e só a
    janela completa achava. Listar faixas não pode varrer os
    clusters do filme inteiro."""

    def _tracks_elem(self):
        entries = b""
        for number, codec, lang, name in (
                (1, "V_MPEGH/ISO/HEVC", None, None),
                (2, "S_TEXT/UTF8", "por", "Português (Brasil)"),
                (3, "S_TEXT/UTF8", "eng", "English")):
            entry = _uint_elem(0xD7, number) \
                + _uint_elem(0x83, 1 if number == 1 else 17) \
                + _str_elem(0x86, codec)
            if lang:
                entry += _str_elem(0x22B59C, lang)
            if name:
                entry += _str_elem(0x536E, name)
            entries += _elem(0xAE, entry)
        return _elem(0x1654AE6B, entries)

    def _head(self):
        return _elem(0x1A45DFA3, _uint_elem(0x4286, 1)
                     + _str_elem(0x4282, "matroska"))

    def test_gigante_esparso_lista_rapido(self):
        # ~12 GB esparsos: cabeçalho válido + cluster gigante.
        # Se listar varresse os clusters, demoraria/quebraria.
        import time as _time
        info = _elem(0x1549A966, _uint_elem(0x2AD7B1, 1000000))
        cluster_head = _ebml_id_bytes(0x1F43B675) \
            + _ebml_size_bytes(12 * 1024 ** 3)
        segment_head = _ebml_id_bytes(0x18538067) \
            + _ebml_size_bytes(None)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(
                folder,
                "Your.Mother.2026.2160p.AMZN.WEB-DL-KyoGo.mkv")
            with open(path, "wb") as f:
                f.write(self._head() + segment_head + info
                        + self._tracks_elem() + cluster_head)
                f.truncate(12 * 1024 ** 3)
            started = _time.time()
            items = core.embedded_track_items(path)
            elapsed = _time.time() - started
        self.assertLess(elapsed, 2.0)
        self.assertEqual([i["track"] for i in items], [2, 3])
        self.assertIn("Português", items[0]["label"])

    def test_tracks_depois_dos_clusters_via_seekhead(self):
        # Tracks no fim do arquivo: pula direto pela SeekHead.
        info = _elem(0x1549A966, _uint_elem(0x2AD7B1, 1000000))
        cluster = _elem(0x1F43B675, _uint_elem(0xE7, 0)
                        + b"\x00" * 4096)
        tracks = self._tracks_elem()
        # SeekHead com posição (relativa ao início dos dados do
        # Segment) das Tracks; tamanho fixo de 8 bytes no uint
        # para a posição não mudar o tamanho do elemento.
        def seek_entry(elem_id, position):
            return _elem(0x4DBB,
                         _elem(0x53AB, _ebml_id_bytes(elem_id))
                         + _elem(0x53AC,
                                 position.to_bytes(8, "big")))
        seekhead_len = len(_elem(0x114D9B74, seek_entry(0x1654AE6B, 0)))
        tracks_pos = seekhead_len + len(info) + len(cluster)
        seekhead = _elem(0x114D9B74,
                         seek_entry(0x1654AE6B, tracks_pos))
        segment = _elem(0x18538067,
                        seekhead + info + cluster + tracks)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "Filme.2026.2160p.mkv")
            with open(path, "wb") as f:
                f.write(self._head() + segment)
            items = core.embedded_track_items(path)
        self.assertEqual([i["track"] for i in items], [2, 3])

    def test_erro_de_leitura_tenta_de_novo_e_nao_prende(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "Filme.mkv")
            with open(path, "wb") as f:
                f.write(b"x" * 1024)
            cache_dir = os.path.join(folder, "cache")
            calls = {"n": 0}

            def flaky(_path):
                calls["n"] += 1
                if calls["n"] == 1:
                    raise OSError("disco ocupado")
                return [{"label": "Português", "track": 2}]

            with mock.patch.object(core, "embedded_track_items",
                                   flaky):
                payload, _fc, _e = core.embedded_tracks_search(
                    path, cache_dir=cache_dir)
            self.assertEqual(payload["status"], "ok")
            self.assertEqual(calls["n"], 2)
            # Erro definitivo grava motivo e nunca é reaproveitado:
            # abrir de novo lê de novo.
            def broken(_path):
                raise core.MkvExtractError(
                    "Este arquivo não parece um MKV válido.",
                    "invalido")

            with mock.patch.object(core, "embedded_track_items",
                                   broken):
                payload, _fc, _e = core.embedded_tracks_search(
                    path, cache_dir=cache_dir, force=True)
            self.assertEqual(payload["status"], "error")
            self.assertIn("MKV válido", payload["error"])
            self.assertFalse(
                core.embedded_cache_fresh(payload, path))



class V134FallbackDownloadTest(unittest.TestCase):
    """Print do Carlos: com a chave colada, o download pela API
    oficial voltou 403 e o app mandou tentar outra legenda, mesmo
    existindo o caminho sem chave para a MESMA legenda."""

    SRT = b"1\n00:00:01,000 --> 00:00:03,000\nOla mundo\n"

    def _resultado(self, kind):
        if kind == "os_api":
            download = {"kind": "os_api", "file_id": 1953599017}
        else:
            download = {"kind": "url",
                        "url": "https://dl.opensubtitles.org/en/"
                               "download/src-api/vrf-x/filead/"
                               "1953599017.gz"}
        return {"source": "OpenSubtitles", "lang": "pt-BR",
                "release": "Filme.2024.1080p.srt",
                "file_name": "Filme.2024.1080p.srt", "year": 2024,
                "downloads": 10, "subtitle_id": "1953599017",
                "download": download}

    def test_dedup_guarda_caminho_alternativo(self):
        parsed = core.parse_filename("Filme.2024.1080p.mkv")
        com_chave = self._resultado("os_api")
        sem_chave = self._resultado("url")
        jobs = [
            ("a", "OpenSubtitles", "titulo", "Filme", "título",
             lambda: [dict(com_chave)]),
            ("b", "OpenSubtitles", "titulo", "Filme", "título",
             lambda: [dict(sem_chave)]),
        ]
        original = core._search_jobs
        core._search_jobs = lambda *a, **k: jobs
        try:
            ordered, _ = core.search_all(parsed, "pt-BR")
        finally:
            core._search_jobs = original
        self.assertEqual(len(ordered), 1)
        self.assertEqual(ordered[0]["download"]["kind"], "os_api")
        self.assertIn(sem_chave["download"],
                      ordered[0].get("download_alt") or [])
        # Cache da caixinha guarda o alternativo junto.
        payload = core.build_submenu_payload("Filme.mkv", "pt-BR",
                                             ordered)
        self.assertIn(sem_chave["download"],
                      payload["items"][0].get("download_alt") or [])

    def test_fallback_403_baixa_sem_chave(self):
        import urllib.error
        from unittest import mock
        result = self._resultado("os_api")
        result["download_alt"] = [self._resultado("url")["download"]]
        erro403 = urllib.error.HTTPError(
            "https://api.opensubtitles.com", 403, "Forbidden",
            None, None)
        urls = []

        def fake_http_get(url, headers=None, timeout=25):
            urls.append(url)
            return self.SRT, None, None

        with mock.patch.object(core.urllib.request, "urlopen",
                               side_effect=erro403), \
                mock.patch.object(core, "http_get", fake_http_get):
            ext, data, _ = core.download_result(
                result, {"opensubtitles_key": "chave-teste"})
        self.assertEqual(ext, ".srt")
        self.assertIn(b"Ola mundo", data)
        self.assertEqual(len(urls), 1)
        self.assertIn("1953599017", urls[0])

    def test_so_api_monta_download_sem_chave_pelo_id(self):
        attempts = core._download_attempts(self._resultado("os_api"))
        self.assertEqual(attempts[0]["kind"], "os_api")
        self.assertIn(
            {"kind": "url",
             "url": "https://dl.opensubtitles.org/en/download/"
                    "file/1953599017"}, attempts)

    def test_tudo_falha_mensagem_clara_uma_vez(self):
        import urllib.error
        from unittest import mock
        result = self._resultado("os_api")
        erro403 = urllib.error.HTTPError(
            "https://api.opensubtitles.com", 403, "Forbidden",
            None, None)

        def fake_http_get(url, headers=None, timeout=25):
            raise core.SourceError(
                "o site recusou o acesso (erro 403); pode ser "
                "limite de downloads ou login")

        with mock.patch.object(core.urllib.request, "urlopen",
                               side_effect=erro403), \
                mock.patch.object(core, "http_get", fake_http_get):
            with self.assertRaises(core.SourceError) as ctx:
                core.download_result(
                    result, {"opensubtitles_key": "chave-teste"})
        msg = str(ctx.exception)
        self.assertIn("limite de downloads do dia ou login", msg)
        self.assertIn("Allow anonymous", msg)
        self.assertEqual(msg.count("Tente outra legenda"), 1)

    def test_log_nao_repete_linha_igual(self):
        # O registro da janela não duplica a mesma mensagem seguida.
        import inspect
        app_path = os.path.join(os.path.dirname(__file__), "..",
                                "app", "app.py")
        with open(app_path, encoding="utf-8") as f:
            source = f.read()
        self.assertIn('if message == last_log["message"]:', source)
        self.assertNotIn(
            '"Tente outra legenda da lista." % e', source)


class PopupFecharTest(unittest.TestCase):
    def test_fechar_da_janela_completa_fecha_o_app(self):
        # Pedido do Carlos: baixando pelo Achar Legenda completo,
        # Fechar no pop-up "Legenda pronta!" fecha o aplicativo.
        import app as app_module
        self.assertEqual(
            app_module.popup_close_action(from_full_window=True), "app")

    def test_fechar_dos_caminhos_avulsos_fecha_so_o_popup(self):
        # Caixinha, extrair e pasta aberta sozinha: sem janela
        # completa atrás, Fechar fecha só o pop-up/janelinha.
        import app as app_module
        self.assertEqual(
            app_module.popup_close_action(from_full_window=False),
            "popup")
        self.assertEqual(app_module.popup_close_action(), "popup")

    def test_popup_da_janela_completa_usa_fechar_app(self):
        app_path = os.path.join(os.path.dirname(__file__), "..",
                                "app", "app.py")
        with open(app_path, encoding="utf-8") as f:
            source = f.read()
        self.assertIn("popup_close_action(True)", source)
        self.assertIn('command=finish_popup', source)
        self.assertNotIn('command=popup.destroy', source)


class V137HelperCaixinhaTest(unittest.TestCase):
    """Carlos: caixinha do Extrair falha em TODOS os MKVs, janela
    completa funciona. Suspeito: Explorer com DLL antiga carregada
    esperando cache com nome da versão dela."""

    def _mkv(self, folder, name="Filme.mkv"):
        data = _make_mkv(
            [{"number": 1, "type": 1, "codec": "V_MPEGH/ISO/HEVC"},
             {"number": 2, "codec": "S_TEXT/UTF8", "language": "por",
              "name": "Português (Brasil)"},
             {"number": 3, "codec": "S_TEXT/UTF8", "language": "eng",
              "name": "English"}],
            [(0, [_block(2, 1000, b"Ola.", duration=2000),
                  _block(3, 1000, b"Hello.", duration=2000)])])
        path = os.path.join(folder, name)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def test_helper_grava_cache_nos_nomes_das_versoes_recentes(self):
        # DLL antiga (v1.3.3-v1.3.6) ainda no Explorer espera
        # faixas-v14/v15/v16/v17: helper novo grava em todos.
        with tempfile.TemporaryDirectory() as folder:
            path = self._mkv(folder)
            cache_dir = os.path.join(folder, "cache")
            payload, _fc, _e = core.embedded_tracks_search(
                path, cache_dir=cache_dir)
            self.assertEqual(payload["status"], "ok")
            for version in ("v14", "v15", "v16", "v17"):
                name = core.embedded_cache_filename(path, version)
                self.assertTrue(name.startswith("faixas-%s-" % version))
                alias = core.read_submenu_cache(
                    os.path.join(cache_dir, name))
                self.assertIsNotNone(alias, version)
                self.assertEqual(len(alias["items"]), 2)
            # Nome do cache congelado: não muda com a versão do app.
            self.assertEqual(core.SUBMENU_CACHE_VERSION, "v17")
            self.assertEqual(core.VERSION, "1.3.7")

    def test_busca_grava_cache_nos_nomes_recentes(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self._mkv(folder)
            cache_dir = os.path.join(folder, "cache")
            payload, _fc, _e = core.submenu_search(
                path, cache_dir=cache_dir,
                search_fn=lambda *a, **k: ([], {}))
            for version in ("v14", "v15", "v16", "v17"):
                name = core.submenu_cache_filename(
                    path, "pt-BR", version)
                self.assertTrue(
                    os.path.isfile(os.path.join(cache_dir, name)),
                    version)

    def test_nome_exato_do_arquivo_do_carlos(self):
        name = ("Your.Mother.Your.Mother.Your.Mother.2026.2160p."
                "AMZN.WEB-DL.DDP5.1.Atmos.DV.HDR10+.H.265-KyoGo.mkv")
        with tempfile.TemporaryDirectory() as folder:
            path = self._mkv(folder, name)
            items = core.embedded_track_items(path)
            payload, _fc, _e = core.embedded_tracks_search(
                path, cache_dir=os.path.join(folder, "cache"))
        self.assertEqual([i["track"] for i in items], [2, 3])
        self.assertEqual(payload["status"], "ok")

    def test_diagnostico_registra_etapas_sem_chave(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self._mkv(folder)
            cache_dir = os.path.join(folder, "cache")
            core.embedded_tracks_search(path, cache_dir=cache_dir)
            diag = os.path.join(folder, "diagnostico.txt")
            with open(diag, encoding="utf-8") as f:
                text = f.read()
        self.assertIn("faixas helper iniciou", text)
        self.assertIn("faixas ok", text)
        self.assertIn("v1.3.7", text)

    def test_tracks_no_fim_sem_seekhead_pela_cauda(self):
        # Tracks depois dos clusters, SEM SeekHead: acha pela
        # cauda do arquivo sem varrer tudo.
        entries = b""
        for number, codec, lang in (
                (1, "V_MPEGH/ISO/HEVC", None),
                (2, "S_TEXT/UTF8", "por")):
            entry = _uint_elem(0xD7, number) \
                + _uint_elem(0x83, 1 if number == 1 else 17) \
                + _str_elem(0x86, codec)
            if lang:
                entry += _str_elem(0x22B59C, lang)
            entries += _elem(0xAE, entry)
        tracks = _elem(0x1654AE6B, entries)
        info = _elem(0x1549A966, _uint_elem(0x2AD7B1, 1000000))
        cluster = _elem(0x1F43B675, _uint_elem(0xE7, 0)
                        + b"\x00" * 8192)
        head = _elem(0x1A45DFA3, _uint_elem(0x4286, 1)
                     + _str_elem(0x4282, "matroska"))
        segment = _elem(0x18538067, info + cluster + tracks)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "Filme.mkv")
            with open(path, "wb") as f:
                f.write(head + segment)
            items = core.embedded_track_items(path)
        self.assertEqual([i["track"] for i in items], [2])
