"""Inspect native presentation in route fixtures without changing wire payloads."""
def rich_text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return ''.join(map(rich_text, value))
    return rich_text(value['text'])

def visible_body(body):
    if isinstance(body, str):
        return body
    assert body['is_rtl'] is True and body['skip_entity_detection'] is True, body
    lines = []
    for block in body['blocks']:
        if block['type'] == 'table':
            cells = block['cells']
            assert cells and all(len(row) == len(cells[0]) for row in cells), block
            for row in cells:
                assert all(cell['valign'] == 'middle' and cell['align'] in ('center', 'left', 'right') for cell in row), row
            if len(cells[0]) == 2:
                lines.extend(rich_text(row[1]['text']) + ': ' + rich_text(row[0]['text']) for row in cells[1:])
            else:
                lines.extend(' | '.join(rich_text(cell['text']) for cell in row) for row in cells)
        elif block['type'] == 'details':
            lines.append(rich_text(block['summary']))
            lines.append(visible_body(dict(body, blocks=block['blocks'])))
        else:
            lines.append(rich_text(block['text']))
    return '\n'.join(lines)


# Follow the actual displayed group before selecting a nested section.
def promotion_section_group(action):
    if action in ('section_eligibility','section_subject','section_transaction','section_scope'):
        return 'group_conditions'
    if action in ('section_schedule','section_limits'):
        return 'group_timing'
    if action in ('section_name','section_code','section_copy','section_link'):
        return 'group_advanced'
    return None
