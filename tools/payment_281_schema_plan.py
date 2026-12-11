#!/usr/bin/env python3
"""Review-only final DDL after verified payment-storage DML and writer fence."""
def statements():
    return ["""DELIMITER //
BEGIN NOT ATOMIC
  IF EXISTS (SELECT 1 FROM payment_attempts a LEFT JOIN pays p ON p.id=a.pay_row_id
      WHERE p.id IS NULL OR BINARY a.order_hash<>BINARY p.hash_id OR a.local_amount_toman<>p.price) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='payment_storage_invoice_original_conflict';
  END IF;
  IF EXISTS (SELECT 1 FROM payment_attempts WHERE wallet_merchant_profile IS NOT NULL) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='payment_storage_unmoved_profile';
  END IF;
END//
DELIMITER ;""",
    "ALTER TABLE payment_attempts DROP COLUMN wallet_merchant_profile, DROP INDEX uq_payment_attempt_order_hash, DROP COLUMN order_hash, DROP COLUMN local_amount_toman;"]


if __name__ == "__main__":
    print("-- Review only: apply the exact payment storage preview first, with verified backup and writer fence.")
    print("-- Stop on error; never use --force.")
    print("\n".join(statements()))
