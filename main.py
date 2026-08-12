import csv
import random
import re
import time
from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

ARQUIVO_ENTRADA = "mdu.csv"
ARQUIVO_SAIDA = "MDU_COM_LAT_LONG.csv"

# rate limit entre requisições
DELAY_MIN_SEGUNDOS = 2.0
DELAY_MAX_SEGUNDOS = 3.5  

# timeout de navegação/página por requisição
PAGE_TIMEOUT_MS = 15000

# Coordenada exata do local (mais precisa que o centro do viewport)
COORD_DATA_REGEX = re.compile(r"!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)")
COORD_URL_REGEX = re.compile(r"@(-?\d+\.\d+),(-?\d+\.\d+),")


def extrair_coordenadas_da_url(url):
    """Extrai lat/lng de uma URL do Google Maps.
    Prioriza !3d..!4d.. (local exato) sobre @lat,lng (centro do viewport).
    """
    match = COORD_DATA_REGEX.search(url)
    if match:
        return match.group(1), match.group(2)

    match = COORD_URL_REGEX.search(url)
    if match:
        return match.group(1), match.group(2)

    return None, None


def buscar_coordenadas(page, endereco, cidade, uf):
    query = f"{endereco}, {cidade} - {uf}, Brasil"
    url = f"https://www.google.com/maps/search/{query.replace(' ', '+')}"

    page.goto(url, wait_until="domcontentloaded", timeout=PAGE_TIMEOUT_MS)

    try:
        # espera a URL mudar para o padrão com @lat,lng (indica que resolveu p/ 1 local)
        page.wait_for_url(re.compile(r"@-?\d+\.\d+,-?\d+\.\d+"), timeout=PAGE_TIMEOUT_MS)
    except PWTimeout:
        # pode ter caído numa lista de resultados (múltiplos matches) - tenta clicar no primeiro
        try:
            primeiro = page.locator("a.hfpxzc").first
            primeiro.wait_for(timeout=PAGE_TIMEOUT_MS)
            primeiro.click()
            page.wait_for_url(re.compile(r"@-?\d+\.\d+,-?\d+\.\d+"), timeout=PAGE_TIMEOUT_MS)
        except PWTimeout:
            pass

    return extrair_coordenadas_da_url(page.url)


def main():
    with open(ARQUIVO_ENTRADA, encoding="utf-8-sig", newline="") as f_in:
        leitor = csv.DictReader(f_in, delimiter=";")
        colunas = leitor.fieldnames
        linhas = list(leitor)

    if "LATITUDE" not in colunas:
        colunas = colunas + ["LATITUDE", "LONGITUDE"]

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)  # headless=True depois de validar
        context = browser.new_context(locale="pt-BR")
        page = context.new_page()

        with open(ARQUIVO_SAIDA, "w", encoding="utf-8-sig", newline="") as f_out:
            escritor = csv.DictWriter(f_out, fieldnames=colunas, delimiter=";")
            escritor.writeheader()

            total = len(linhas)
            for i, linha in enumerate(linhas, start=1):
                endereco = linha["ENDEREÇO COMPLETO"]
                cidade = linha["CIDADE"]
                uf = linha["UF"]

                try:
                    lat, lon = buscar_coordenadas(page, endereco, cidade, uf)
                except Exception as erro:
                    print(f"[{i}/{total}] erro: {erro}")
                    lat, lon = None, None

                linha["LATITUDE"] = lat or ""
                linha["LONGITUDE"] = lon or ""

                status = "ok" if lat else "nao encontrado"
                print(f"[{i}/{total}] {cidade} - {status}")

                escritor.writerow(linha)
                f_out.flush()

                # rate limit: nao dispara a proxima ate esperar o intervalo, exceto na ultima linha
                if i < total:
                    espera = random.uniform(DELAY_MIN_SEGUNDOS, DELAY_MAX_SEGUNDOS)
                    time.sleep(espera)

        browser.close()


if __name__ == "__main__":
    main()