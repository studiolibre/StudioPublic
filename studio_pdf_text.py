"""Texto de um PDF, linha a linha, mantendo as colunas (peça comum, usada pelo Finance e pelo Health). Tenta pdftotext e depois pypdf."""
import io
import shutil
import subprocess


class ErroPdf(Exception):
    """O PDF não pôde ser lido; a mensagem já é de produto."""


ERRO = ErroPdf
INSTALAR_PDF = "Não achei como ler PDF. Instale um destes: 'pip install pypdf' (no venv do StudioLibre) ou 'brew install poppler'."


def texto_do_pdf(dados: bytes) -> str:
    """Texto do PDF, linha a linha, mantendo as colunas. Tenta pdftotext, depois pypdf."""
    ultimo = ""
    exe = shutil.which("pdftotext")
    if exe:
        try:
            r = subprocess.run([exe, "-layout", "-", "-"], input=dados, capture_output=True, timeout=60)
            txt = r.stdout.decode("utf-8", "replace")
            if txt.strip():
                return txt
            ultimo = "o PDF não tem texto (pode ser imagem escaneada)"
        except (OSError, subprocess.SubprocessError):
            ultimo = "o pdftotext falhou"
    try:
        import pypdf  # noqa: WPS433
    except ImportError:
        if exe:
            raise ERRO("Não consegui ler o PDF: " + (ultimo or "sem texto") + ".")
        raise ERRO(INSTALAR_PDF)
    try:
        leitor = pypdf.PdfReader(io.BytesIO(dados))
        if leitor.is_encrypted:
            try:
                leitor.decrypt("")
            except Exception:  # noqa: BLE001
                raise ERRO("O PDF tem senha. Abra-o, salve uma cópia sem senha e tente de novo.")
        paginas = []
        for p in leitor.pages:
            try:
                paginas.append(p.extract_text(extraction_mode="layout") or "")
            except TypeError:
                paginas.append(p.extract_text() or "")
        txt = "\n".join(paginas)
    except ERRO:
        raise
    except Exception as ex:  # noqa: BLE001
        raise ERRO(f"Não consegui ler o PDF ({type(ex).__name__}).")
    if not txt.strip():
        raise ERRO("O PDF não tem texto que eu consiga ler (pode ser imagem escaneada).")
    return txt
