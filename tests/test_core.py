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
            r"C:\Users\Carlos\AppData\Local\BuscadorDeLegendas\python\AcharLegenda.exe",
            r"C:\Users\Carlos\AppData\Local\BuscadorDeLegendas\app\app.py",
            r"C:\Users\Carlos\AppData\Local\BuscadorDeLegendas\app\icon.ico")
        commands = [v for k, n, v in entries if k.endswith("\\command")]
        self.assertEqual(len(commands), len(core.VIDEO_EXTS))
        for cmd in commands:
            self.assertTrue(cmd.endswith('"%1"'))
            self.assertIn("--gui", cmd)
            self.assertIn("AcharLegenda.exe", cmd)
            self.assertNotIn("pythonw.exe", cmd)
        labels = [v for k, n, v in entries if n == "" and
                  not k.endswith("\\command")]
        self.assertTrue(all(v == "Achar legenda" for v in labels))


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
        self.assertTrue(a.startswith("submenu-v9-"))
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
        self.assertEqual(core.VERSION, "1.2.8")
        self.assertEqual(core.MENU_DLL_NAME, "AcharLegendaMenu-1.2.8.dll")
        # Mesmo CLSID de antes: migracao sem duplicar item.
        self.assertEqual(core.MENU_CLSID,
                         "{7B3F2A91-4C6D-4E8A-9F21-5A8C3D6E1B47}")

    def test_registro_sem_nome_antigo(self):
        dll = r"C:\App\AcharLegendaMenu-1.2.8.dll"
        entries = core.submenu_registry_entries(dll)
        values = [v for _k, _n, v in entries]
        keys = [k for k, _n, _v in entries]
        self.assertIn("Achar Legenda", values)
        self.assertNotIn("Buscador de Legendas", values)
        self.assertTrue(all("ContextMenuHandlers\\AcharLegenda" in k
                            for k in keys if "ContextMenuHandlers" in k))
        simple = core.registry_entries("AcharLegenda.exe", "app.py",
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
        self.assertTrue(name.startswith("submenu-v9-"))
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
    """Processo aparece como "Achar Legenda" no Gerenciador."""

    def test_nomes_do_processo(self):
        self.assertEqual(core.PROCESS_EXE_NAME, "AcharLegenda.exe")
        self.assertEqual(core.FALLBACK_EXE_NAME, "pythonw.exe")

    def test_prefere_nome_bonito_e_reserva_pythonw(self):
        install = r"C:\Users\Carlos\AppData\Local\BuscadorDeLegendas"
        bonito = os.path.join(install, "python", "AcharLegenda.exe")
        reserva = os.path.join(install, "python", "pythonw.exe")
        self.assertEqual(
            core.process_exe_path(install, exists=lambda p: True), bonito)
        self.assertEqual(
            core.process_exe_path(
                install, exists=lambda p: p.endswith("pythonw.exe")),
            reserva)
        # Sem nenhum dos dois, aponta o bonito (launcher reextrai).
        self.assertEqual(
            core.process_exe_path(install, exists=lambda p: False), bonito)

    def test_recursos_do_executavel_do_processo(self):
        # Gera a partir do pythonw embutido do payload do build e
        # confere FileDescription/ProductName/versão/ícones nos
        # recursos do PE (é isso que a aba Processos mostra).
        root = os.path.join(os.path.dirname(__file__), "..")
        source = os.path.join(root, "build", "payload", "python",
                              "pythonw.exe")
        icon = os.path.join(root, "app", "icon.ico")
        if not os.path.isfile(source):
            self.skipTest("payload do build não presente")
        sys.path.insert(0, os.path.join(root, "build"))
        import make_process_exe
        with tempfile.TemporaryDirectory() as folder:
            out = os.path.join(folder, "AcharLegenda.exe")
            make_process_exe.make_process_exe(source, icon, out, "1.2.8")
            info = make_process_exe.inspect(out)
        version = next(r for r in info["resources"] if r["type"] == 16)
        self.assertEqual(version["strings"]["FileDescription"],
                         "Achar Legenda")
        self.assertEqual(version["strings"]["ProductName"],
                         "Achar Legenda")
        self.assertEqual(version["strings"]["OriginalFilename"],
                         "AcharLegenda.exe")
        self.assertEqual(version["strings"]["FileVersion"], "1.2.8")
        self.assertEqual(version["fixed"]["file_version"], "1.2.8.0")
        self.assertIn("Python Software Foundation",
                      version["strings"]["LegalCopyright"])
        group = next(r for r in info["resources"] if r["type"] == 14)
        self.assertEqual(group["icon_sizes"],
                         [16, 20, 24, 32, 40, 48, 64, 128, 256])
        # Manifesto original preservado.
        self.assertTrue(any(r["type"] == 24 for r in info["resources"]))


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
