from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.database import engine, Base, SessionLocal
from app.routers import auth, incidents, action_items, templates, reminders, similar_incidents, export, users, timezone
from app.routers.templates import init_default_templates
from app.auth import get_password_hash
from app import models

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="事故复盘 API",
    description="记录告警从触发至关闭的关键时间节点、责任组、影响范围及改进措施，形成结构化复盘记录",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup_event():
    db = SessionLocal()
    try:
        init_default_templates(db)
        _init_default_admin(db)
    finally:
        db.close()


def _init_default_admin(db):
    admin = db.query(models.User).filter(models.User.username == settings.DEFAULT_ADMIN_USERNAME).first()
    if not admin:
        hashed_password = get_password_hash(settings.DEFAULT_ADMIN_PASSWORD)
        admin_user = models.User(
            username=settings.DEFAULT_ADMIN_USERNAME,
            email="admin@example.com",
            full_name="系统管理员",
            hashed_password=hashed_password,
            role=models.UserRole.ADMIN,
            is_active=True,
            is_default_password=True
        )
        db.add(admin_user)
        db.commit()
        print(f"默认管理员账号已创建: {settings.DEFAULT_ADMIN_USERNAME} / {settings.DEFAULT_ADMIN_PASSWORD}")


@app.get("/", tags=["根路径"])
async def root():
    return {
        "message": "事故复盘 API 服务运行中",
        "version": "1.0.0",
        "docs": "/docs",
        "api_prefix": settings.API_V1_STR
    }


@app.get("/health", tags=["健康检查"])
async def health_check():
    return {"status": "healthy"}


app.include_router(auth.router, prefix=settings.API_V1_STR)
app.include_router(incidents.router, prefix=settings.API_V1_STR)
app.include_router(action_items.router, prefix=settings.API_V1_STR)
app.include_router(templates.router, prefix=settings.API_V1_STR)
app.include_router(reminders.router, prefix=settings.API_V1_STR)
app.include_router(similar_incidents.router, prefix=settings.API_V1_STR)
app.include_router(export.router, prefix=settings.API_V1_STR)
app.include_router(users.router, prefix=settings.API_V1_STR)
app.include_router(timezone.router, prefix=settings.API_V1_STR)
