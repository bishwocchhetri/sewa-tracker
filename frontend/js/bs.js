// Bikram Sambat month lengths for BS 2070-2095 and conversion helpers.
// No external library: BS 2070-01-01 = AD 2013-04-14.
export const BS_START_YEAR = 2070;
export const BS_END_YEAR = 2095;
const BS_EPOCH_AD = Date.UTC(2013, 3, 14);
const BS_DATA = {
  2070: [31, 31, 31, 32, 31, 31, 29, 30, 30, 29, 30, 30],
  2071: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
  2072: [31, 32, 31, 32, 31, 30, 30, 29, 30, 29, 30, 30],
  2073: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
  2074: [31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30],
  2075: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
  2076: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30],
  2077: [31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31],
  2078: [31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30],
  2079: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
  2080: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30],
  2081: [31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31],
  2082: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
  2083: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
  2084: [31, 31, 32, 31, 31, 30, 30, 30, 29, 30, 30, 30],
  2085: [31, 32, 31, 32, 30, 31, 30, 30, 29, 30, 30, 30],
  2086: [30, 32, 31, 32, 31, 30, 30, 30, 29, 30, 30, 30],
  2087: [31, 31, 32, 31, 31, 31, 30, 29, 30, 30, 30, 30],
  2088: [30, 31, 32, 32, 30, 31, 30, 30, 29, 30, 30, 30],
  2089: [30, 32, 31, 32, 31, 30, 30, 30, 29, 30, 30, 30],
  2090: [30, 32, 31, 32, 31, 30, 30, 30, 29, 30, 30, 30],
  2091: [31, 31, 32, 31, 31, 31, 30, 30, 29, 30, 30, 30],
  2092: [30, 31, 32, 32, 31, 30, 30, 30, 29, 30, 30, 30],
  2093: [30, 32, 31, 32, 31, 30, 30, 30, 29, 30, 30, 30],
  2094: [31, 31, 32, 31, 31, 30, 30, 30, 29, 30, 30, 30],
  2095: [31, 31, 32, 31, 31, 31, 30, 29, 30, 30, 30, 30],
};
export const BS_MONTHS_NE = ['वैशाख','जेठ','असार','श्रावण','भदौ','असोज','कार्तिक','मंसिर','पुष','माघ','फागुन','चैत'];
export const BS_MONTHS_EN = ['Baishakh','Jestha','Asar','Shrawan','Bhadra','Asoj','Kartik','Mangsir','Poush','Magh','Falgun','Chaitra'];
export const BS_WEEKDAYS_NE = ['आइत','सोम','मंगल','बुध','बिहि','शुक्र','शनि'];
export const BS_WEEKDAYS_EN = ['Sun','Mon','Tue','Wed','Thu','Fri','Sat'];
const NEPALI_DIGITS = '०१२३४५६७८९';

export function toNepaliDigits(value) {
  return String(value).replace(/[0-9]/g, (d) => NEPALI_DIGITS[Number(d)]);
}
export function fromNepaliDigits(value) {
  return String(value).replace(/[०-९]/g, (d) => String(NEPALI_DIGITS.indexOf(d)));
}
export function bsMonthDays(year, month) {
  const row = BS_DATA[year];
  if (!row) throw new Error('BS year out of range');
  return row[month - 1];
}
export function bsToAd(year, month, day) {
  if (!BS_DATA[year] || month < 1 || month > 12 || day < 1 || day > bsMonthDays(year, month)) throw new Error('Invalid BS date');
  let offset = 0;
  for (let y = BS_START_YEAR; y < year; y += 1) offset += BS_DATA[y].reduce((a, b) => a + b, 0);
  for (let m = 1; m < month; m += 1) offset += BS_DATA[year][m - 1];
  offset += day - 1;
  return new Date(BS_EPOCH_AD + offset * 86400000);
}
export function adToBs(value) {
  const date = value instanceof Date ? value : new Date(value);
  const utc = Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), date.getUTCDate());
  let remaining = Math.floor((utc - BS_EPOCH_AD) / 86400000);
  if (remaining < 0) throw new Error('Date before BS range');
  let year = BS_START_YEAR;
  while (year <= BS_END_YEAR) {
    const days = BS_DATA[year].reduce((a, b) => a + b, 0);
    if (remaining < days) break;
    remaining -= days;
    year += 1;
  }
  if (year > BS_END_YEAR) throw new Error('Date after BS range');
  let month = 1;
  while (month <= 12) {
    const md = BS_DATA[year][month - 1];
    if (remaining < md) break;
    remaining -= md;
    month += 1;
  }
  return { year, month, day: remaining + 1 };
}
export function isoToBs(iso) {
  if (!iso) return null;
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return null;
  // Convert the instant to Nepal time (UTC+05:45) before taking the date.
  const nepal = new Date(date.getTime() + (5 * 60 + 45) * 60000);
  return adToBs(new Date(Date.UTC(nepal.getUTCFullYear(), nepal.getUTCMonth(), nepal.getUTCDate())));
}
export function bsToIso(year, month, day) {
  const d = bsToAd(year, month, day);
  return d.toISOString().slice(0, 10);
}
export function formatBsParts(parts, lang = 'ne', numerals = 'ne') {
  if (!parts) return '';
  const month = lang === 'ne' ? BS_MONTHS_NE[parts.month - 1] : BS_MONTHS_EN[parts.month - 1];
  let text = lang === 'ne' ? `${parts.year} ${month} ${parts.day} गते` : `${parts.day} ${month} ${parts.year} BS`;
  if (numerals === 'ne') text = toNepaliDigits(text);
  return text;
}
export function formatBsIso(iso, lang = 'ne', numerals = 'ne') {
  return formatBsParts(isoToBs(iso), lang, numerals);
}
export function parseBsInput(value) {
  const clean = fromNepaliDigits(String(value || '').trim()).replace(/\//g, '-');
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(clean);
  if (!m) return null;
  const year = Number(m[1]), month = Number(m[2]), day = Number(m[3]);
  try { bsToAd(year, month, day); } catch { return null; }
  return { year, month, day };
}
