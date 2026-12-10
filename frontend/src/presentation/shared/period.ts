/**
 * Utilidades de período compartilhadas pelas telas.
 *
 * Ficam fora dos componentes para não misturar export de função com export de
 * componente (quebra o Fast Refresh e gera warning no oxlint).
 */

/** Retorna o mês corrente no formato `YYYY-MM`, usado como período padrão. */
export const currentPeriod = (): string => {
  const now = new Date();
  const month = String(now.getMonth() + 1).padStart(2, '0');
  return `${now.getFullYear()}-${month}`;
};
