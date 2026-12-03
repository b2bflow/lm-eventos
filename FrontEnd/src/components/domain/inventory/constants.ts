/** Linhas fixas do estoque. A equipe cria outras pelo dropdown de linha (LineSelect); a lista completa
 * vem de GET /inventory/lines/ (useInventoryLines) e esta serve enquanto carrega. */
export const INVENTORY_LINES = ["Q30", "Q15", "Som", "Iluminação", "Vídeo", "Palco e praticáveis", "Acessórios"];
export const BILLING_UNITS = ["metro", "unidade", "m²", "placa", "sistema", "par", "conjunto", "cachê"];

/** Mesmo limite do backend (inventory/lines.py). */
export const MAX_LINE_LENGTH = 40;

/** Chave de comparação da linha: sem acento, minúsculas, sem espaço repetido ("iluminacao" = "Iluminação"). */
export const lineKey = (line: string) =>
  line.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/\s+/g, " ").trim();
