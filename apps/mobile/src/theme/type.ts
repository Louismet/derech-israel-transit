/**
 * Heebo carries Hebrew, Arabic-adjacent Latin and tabular digits in one family,
 * so the RTL product keeps a single typeface across all three content languages.
 * Each weight is a separate registered family: set `fontFamily`, never `fontWeight`.
 */
export const fonts = {
  regular: 'Heebo_400Regular',
  medium: 'Heebo_500Medium',
  bold: 'Heebo_700Bold',
  black: 'Heebo_800ExtraBold',
} as const;
