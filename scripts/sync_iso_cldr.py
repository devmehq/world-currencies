"""Sync data/world-currencies.json with ISO 4217 and Unicode CLDR.

    python3 scripts/sync_iso_cldr.py            # rewrite the data file, print what changed
    python3 scripts/sync_iso_cldr.py --check    # print what would change, exit 1 if anything would

From ISO 4217 List One (SIX, the maintenance agency): `iso.number`, `decimalDigits` (ISO minor units), and the
removal of codes ISO no longer lists. From CLDR `currencyData`: `rounding` (the cash rounding step: 0.05 for CHF,
1 where cash has no minor unit, 0 for none) and `countries` (every region where the currency is legal tender today, the
main country first).
Names, symbols, units and denominations are curated in the data file and left as they are.
"""

import json
import sys
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ISO_LIST_ONE = 'https://www.six-group.com/dam/download/financial-information/data-center/iso-currrency/lists/list-one.xml'
CLDR_CURRENCY_DATA = 'https://raw.githubusercontent.com/unicode-org/cldr-json/49.0.0/cldr-json/cldr-core/supplemental/currencyData.json'
DATA_FILE = Path(__file__).resolve().parent.parent / 'data' / 'world-currencies.json'
# CLDR regions that are not ISO 3166-1 countries: Eurozone, EU, Canary Islands, Diego Garcia, Tristan da Cunha, Ascension.
NOT_COUNTRIES = {'EA', 'EU', 'IC', 'DG', 'TA', 'AC'}
# ISO codes left out: funds, metals, accounting and test units, and the Salvadoran colón (legal tender, out of
# circulation since El Salvador adopted the US dollar in 2001).
NOT_CIRCULATING = {'BOV', 'CHE', 'CHW', 'CLF', 'COU', 'MXV', 'USN', 'UYI', 'UYW', 'XAD', 'XAG', 'XAU', 'XBA', 'XBB', 'XBC', 'XBD', 'XDR', 'XPD', 'XPT', 'XSU', 'XTS', 'XUA', 'XXX', 'SVC'}


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={'User-Agent': 'world-currencies-sync/1.0'})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def iso_list_one() -> tuple[str, dict[str, tuple[str, str]]]:
    root = ET.fromstring(fetch(ISO_LIST_ONE))
    codes = {entry.findtext('Ccy'): (entry.findtext('CcyNbr'), entry.findtext('CcyMnrUnts')) for entry in root.iter('CcyNtry') if entry.findtext('Ccy')}
    return root.attrib['Pblshd'], codes


def cldr_currency_data() -> tuple[dict, dict[str, list[str]]]:
    data = json.loads(fetch(CLDR_CURRENCY_DATA))['supplemental']['currencyData']
    tender: dict[str, list[str]] = {}
    for region, history in data['region'].items():
        for entry in history:
            for code, period in entry.items():
                if '_to' not in period and period.get('_tender') != 'false' and region not in NOT_COUNTRIES:
                    tender.setdefault(code, []).append(region)
    return data['fractions'], {code: sorted(regions) for code, regions in tender.items()}


def cash_rounding(fractions: dict, code: str) -> float:
    fraction = fractions.get(code, fractions['DEFAULT'])
    digits = int(fraction['_digits'])
    cash_digits = int(fraction.get('_cashDigits', digits))
    step = int(fraction.get('_cashRounding', fraction['_rounding']))
    if step:
        return round(step * 10**-cash_digits, 6)
    return round(10**-cash_digits, 6) if cash_digits < digits else 0


def countries(current: list[str], tender: list[str] | None) -> list[str]:
    """CLDR's regions in the data's order (the main country first), the new ones after; the data's own when CLDR has none."""
    if not tender:
        return current
    return [region for region in current if region in tender] + [region for region in tender if region not in current]


def main() -> int:
    check = '--check' in sys.argv
    currencies = json.loads(DATA_FILE.read_text())
    published, iso = iso_list_one()
    fractions, tender = cldr_currency_data()
    changes: list[str] = []

    for code in sorted(currencies):
        if code not in iso:
            changes.append(f'{code}: removed, no longer in ISO 4217 List One')
            del currencies[code]
            continue
        currency = currencies[code]
        number, minor_units = iso[code]
        updates = {
            'iso': {**currency['iso'], 'number': number},
            'rounding': cash_rounding(fractions, code),
            'countries': countries(currency['countries'], tender.get(code)),
        }
        if minor_units.isdigit():
            updates['decimalDigits'] = int(minor_units)
        for field, value in updates.items():
            if currency.get(field) != value:
                changes.append(f'{code}.{field}: {json.dumps(currency.get(field), ensure_ascii=False)} -> {json.dumps(value, ensure_ascii=False)}')
                currency[field] = value

    missing = sorted(set(iso) - set(currencies) - NOT_CIRCULATING)
    print(f'ISO 4217 List One published {published}; CLDR currencyData 49.0.0')
    print('\n'.join(changes) or 'no changes')
    if missing:
        print(f'In ISO 4217 but not in the data (add them by hand): {", ".join(missing)}')
    if check:
        return 1 if changes else 0
    DATA_FILE.write_text(json.dumps(dict(sorted(currencies.items())), ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
