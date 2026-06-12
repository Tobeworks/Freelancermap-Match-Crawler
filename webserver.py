import os
from datetime import datetime, timedelta

from flask import Flask, render_template, request
from sqlalchemy import func
from sqlmodel import Session, col, select
from werkzeug.middleware.proxy_fix import ProxyFix

from database import create_db_and_tables, engine
from models import Match, Project
from version import __version__

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_DIR = os.path.join(BASE_DIR, "templates")

app = Flask(__name__, template_folder=TEMPLATE_DIR)
app.wsgi_app = ProxyFix(app.wsgi_app)

create_db_and_tables()


@app.context_processor
def inject_version():
    return {"version": __version__}


@app.route("/")
def index():
    page = request.args.get("page", 1, type=int)
    per_page = 20
    offset = (page - 1) * per_page

    with Session(engine) as session:
        total_matches = session.exec(
            select(func.count(Match.id)).where(Match.match_score >= 30)
        ).one()
        total_pages = (total_matches + per_page - 1) // per_page

        rows = session.exec(
            select(Match)
            .where(Match.match_score >= 30)
            .order_by(Match.match_score.desc())
            .offset(offset)
            .limit(per_page)
        ).all()

    matches = [m.model_dump() for m in rows]
    return render_template(
        "index.html",
        matches=matches,
        page=page,
        total_pages=total_pages,
        total_matches=total_matches,
    )


@app.route("/project/<int:project_id>")
def project_detail(project_id):
    with Session(engine) as session:
        match = session.exec(
            select(Match).where(Match.project_id == project_id)
        ).first()

    if not match:
        return "Project not found", 404

    return render_template("project_detail.html", project=match.model_dump())


@app.route("/statistics")
def statistics():
    seven_days_ago = (datetime.now(datetime.UTC) - timedelta(days=7)).strftime(
        "%Y-%m-%d %H:%M:%S"
    )

    with Session(engine) as session:
        stats_row = session.exec(
            select(
                func.avg(Match.match_score).label("avg_score"),
                func.count(Match.id).label("total_matches"),
                func.max(Match.match_date).label("latest_match"),
                func.min(Project.created_date).label("oldest_project"),
                func.count(func.distinct(Project.company)).label("unique_companies"),
            )
            .join(Project, Project.id == Match.project_id)
            .where(col(Match.match_date) >= seven_days_ago)
        ).one()
        stats = dict(stats_row._mapping)

        all_scores = session.exec(select(Match.match_score)).all()
        score_distribution = [
            {"score_range": "0-30", "count": sum(1 for s in all_scores if s < 30)},
            {
                "score_range": "30-50",
                "count": sum(1 for s in all_scores if 30 <= s < 50),
            },
            {
                "score_range": "50-70",
                "count": sum(1 for s in all_scores if 50 <= s < 70),
            },
            {"score_range": "70-100", "count": sum(1 for s in all_scores if s >= 70)},
        ]

        top_rows = session.exec(
            select(
                Project.company,
                func.count(Match.id).label("project_count"),
                func.avg(Match.match_score).label("avg_match_score"),
            )
            .join(Match, Match.project_id == Project.id)
            .where(Project.company != "N/A")
            .group_by(Project.company)
            .order_by(func.count(Match.id).desc())
            .limit(10)
        ).all()
        top_companies = [
            {"company": r[0], "project_count": r[1], "avg_match_score": r[2]}
            for r in top_rows
        ]

    return render_template(
        "statistics.html",
        stats=stats,
        score_distribution=score_distribution,
        top_companies=top_companies,
    )


if __name__ == "__main__":
    print(f"Database: {engine.url}")
    app.run(debug=True)
