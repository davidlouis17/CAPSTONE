"""Ganti kata sandi akun admin dan manajemen COE secara aman sebelum deploy produksi.

Jalankan dari root folder proyek:
    python scripts/change_admin_passwords.py
"""
import getpass
from app.database import db_session
from app.security import hash_password


def main() -> None:
    targets = [
        ("admin@localthrift.id", "Admin Kurasi COE"),
        ("manajemen@localthrift.id", "Manajemen COE"),
    ]
    print("=== Rotasi Kata Sandi Akun Produksi Local Thrift ===")
    print("Minimal 8 karakter. Kosongkan (Enter) jika ingin melewati akun tersebut.\n")

    updated = 0
    with db_session() as conn:
        for email, label in targets:
            row = conn.execute(
                "SELECT admin_id, full_name FROM admins WHERE email = ?", (email,)
            ).fetchone()
            if not row:
                print(f"[SKIP] Akun {email} tidak ditemukan di database.")
                continue

            pw1 = getpass.getpass(f"Kata sandi baru untuk {label} ({email}): ").strip()
            if not pw1:
                print(f"  -> Dilewati ({email}).\n")
                continue
            if len(pw1) < 8:
                print("  -> GAGAL: Kata sandi minimal 8 karakter.\n")
                continue
            pw2 = getpass.getpass("Ulangi kata sandi baru: ").strip()
            if pw1 != pw2:
                print("  -> GAGAL: Konfirmasi kata sandi tidak cocok.\n")
                continue

            conn.execute(
                "UPDATE admins SET password_hash = ? WHERE admin_id = ?",
                (hash_password(pw1), row["admin_id"]),
            )
            updated += 1
            print(f"  -> OK: Kata sandi {email} berhasil diperbarui.\n")

    print(f"Selesai. Total akun diperbarui: {updated}")


if __name__ == "__main__":
    main()
