"""Checks for the MyLists packaging choice. Needs no server: python3 dev/test_pack_option.py"""
import ast
import pathlib

src = (pathlib.Path(__file__).parent.parent / 'inventree_supplier_panel' / 'digikey.py').read_text()
func = next(n for n in ast.parse(src).body if getattr(n, 'name', '') == 'select_pack_option')
scope = {}
exec(compile(ast.Module([func], []), 'digikey.py', 'exec'), scope)
select = scope['select_pack_option']


def opt(sku, pack, moq, price):
    return {'DigiKeyPartNumber': sku, 'PackType': pack, 'MinimumOrderQuantity': moq,
            'CalculatedUnitPrice': price, 'ExtendedPrice': price * 10}


def part(requested, resolved, options, index=0):
    return {'RequestedPartNumber': requested, 'DigiKeyPartNumber': resolved,
            'Quantities': [{'QuantityRequested': 10, 'SelectedPackOptionIndex': index, 'PackOptions': options}]}


TAPE = [opt('296-1226-1-ND', 'CT', 1, 1.182), opt('296-1226-6-ND', 'DKR', 1, 1.882),
        opt('296-1226-2-ND', 'TR', 2000, 0.80953)]

# Cut tape requested, MyLists answers with the reel's number: cut tape wins
assert select(part('296-1226-1-ND', '296-1226-2-ND', TAPE))['PackType'] == 'CT'
# A reel that really was requested keeps the reel's minimum quantity
assert select(part('296-1226-2-ND', '296-1226-2-ND', TAPE))['MinimumOrderQuantity'] == 2000
# Requested by manufacturer number: use the resolved number
assert select(part('SN74LVC16244ADGGR', '296-1226-6-ND', TAPE))['PackType'] == 'DKR'
# Neither number is an option: use the packaging MyLists selected
assert select(part('X', 'Y', TAPE, index=1))['PackType'] == 'DKR'
# Obsolete part without options
assert select(part('X', 'Y', []))['PackType'] == 'Obsolete'
print('5 checks passed')
