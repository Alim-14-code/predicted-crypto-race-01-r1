#!/usr/bin/env python3
"""
Validate PREDICTED.json receipt and copy to output directory.
"""
import os
import json
import re
import sys
import shutil


def validate_handle(handle: str) -> bool:
    return bool(re.match(r'^[a-z0-9-]+$', handle))


def validate_client_order_id(cid: str) -> bool:
    return bool(re.match(r'^mf1:[a-z2-7]{40}$', cid))


def validate_receipt_match(order: dict, receipt: dict) -> bool:
    return (
        receipt.get('client_order_id') == order.get('client_order_id') and
        receipt.get('order_id') == order.get('id') and
        receipt.get('agent_id') == order.get('agent_id')
    )


def validate_agent_id_prefix(agent_id: str) -> bool:
    return isinstance(agent_id, str) and agent_id.startswith('agt_')


def validate_filled_qty(order: dict) -> bool:
    return str(order.get('filled_qty', '')).strip() == '0'


def validate_signature(receipt: dict) -> bool:
    sig = receipt.get('signature', '')
    return bool(sig and isinstance(sig, str) and len(sig) > 0)


def main() -> int:
    bot_dir = os.environ.get('MAKEFUN_BOT_DIR', '/bot')
    output_dir = os.environ.get('MAKEFUN_OUTPUT_DIR', '/output')

    predicted_path = os.path.join(bot_dir, 'PREDICTED.json')

    try:
        with open(predicted_path, 'r') as f:
            data = json.load(f)
    except Exception as e:
        print(f"Failed to read PREDICTED.json: {e}", file=sys.stderr)
        return 1

    handle = data.get('handle', '')
    order = data.get('order', {})
    receipt = data.get('receipt', {})

    if not validate_handle(handle):
        print(f"Invalid handle: {handle}", file=sys.stderr)
        return 1

    if not validate_client_order_id(order.get('client_order_id', '')):
        print(f"Invalid client_order_id: {order.get('client_order_id')}", file=sys.stderr)
        return 1

    if not validate_receipt_match(order, receipt):
        print("Receipt fields do not match order", file=sys.stderr)
        return 1

    agent_id = order.get('agent_id', '')
    if not validate_agent_id_prefix(agent_id):
        print(f"Invalid agent_id prefix: {agent_id}", file=sys.stderr)
        return 1

    if not validate_filled_qty(order):
        print(f"filled_qty not zero: {order.get('filled_qty')}", file=sys.stderr)
        return 1

    if not validate_signature(receipt):
        print("Missing or empty signature", file=sys.stderr)
        return 1

    try:
        os.makedirs(output_dir, exist_ok=True)
        output_path = os.path.join(output_dir, 'PREDICTED.json')
        shutil.copy2(predicted_path, output_path)
        print(json.dumps(data, indent=2))
    except Exception as e:
        print(f"Failed to write output: {e}", file=sys.stderr)
        return 1

    return 0


if __name__ == '__main__':
    sys.exit(main())