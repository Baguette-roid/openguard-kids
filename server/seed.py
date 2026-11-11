from app.db import SessionLocal
from app.models import Child, Parent
from app.security import hash_password


def main():
    with SessionLocal() as db:
        p = Parent(email="phuhuynh@demo.local", pw_hash=hash_password("DemoPassword123"))
        p.children = [Child(name="Bé Na", birth_year=2016)]
        db.add(p)
        db.commit()


if __name__ == "__main__":
    main()
