from app.database import init_db

init_db()  # 새 모델 테이블 보장 (create_all은 기존 테이블엔 no-op)
