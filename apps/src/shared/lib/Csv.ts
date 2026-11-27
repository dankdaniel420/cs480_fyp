/**
 * CSV for spreadsheets: UTF-8 with a BOM so Excel reads non-ASCII
 * text, CRLF line ends, RFC 4180 quoting, and a leading `'` on any text that would run as a formula.
 * Host names and notes come from the feed and are not trusted.
 */

export type CsvCell = string | number | null | undefined

const FORMULA_START = /^[=+\-@\t\r]/

function cell(value: CsvCell): string {
  if (value === null || value === undefined) return ''
  // A number is a number even when negative; only text can be mistaken for a formula.
  const text = typeof value === 'number' ? String(value) : FORMULA_START.test(value) ? `'${value}` : value
  return /[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text
}

export function toCsv(columns: string[], rows: CsvCell[][]): string {
  return `﻿${[columns, ...rows].map((row) => row.map(cell).join(',')).join('\r\n')}\r\n`
}
