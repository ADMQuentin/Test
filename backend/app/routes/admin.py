"""Administration routes — reset / purge."""
from __future__ import annotations

import os
import shutil
from datetime import datetime

from fastapi import APIRouter

from app.database import Document, ExtractedField, Action, Export, get_session, db_run, UPLOAD_DIR

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.delete("/reset")
async def reset_all():
    """Purge toutes les données : collections MongoDB + fichiers uploadés.

    Cette action est irréversible. Elle supprime :
    - Tous les documents (table documents)
    - Tous les champs extraits (table extracted_fields)
    - Toutes les actions / journaux (table actions)
    - Tous les exports (table exports)
    - Tous les fichiers dans le dossier uploads
    """
    deleted_files = 0
    deleted_rows = 0

    def _purge_db():
        nonlocal deleted_rows
        with get_session() as session:
            deleted_rows += session.query(Action).delete()
            deleted_rows += session.query(ExtractedField).delete()
            deleted_rows += session.query(Export).delete()
            deleted_rows += session.query(Document).delete()
            session.commit()

    await db_run(_purge_db)

    # Supprimer les fichiers uploadés
    if os.path.isdir(UPLOAD_DIR):
        for fname in os.listdir(UPLOAD_DIR):
            fpath = os.path.join(UPLOAD_DIR, fname)
            try:
                os.remove(fpath)
                deleted_files += 1
            except OSError:
                pass

    return {
        "ok": True,
        "deleted_rows": deleted_rows,
        "deleted_files": deleted_files,
        "reset_at": datetime.utcnow().isoformat(),
    }


@router.get("/demo-seed")
async def demo_seed_status():
    """Contenu du jeu de démo de référence (backend/app/data/demo_seed)."""
    from app import demo

    def _status():
        seed = demo.seed_status()
        # The demo set shipped with the app counts as available: the reset loads it by itself.
        seed["ready"] = seed["ready"] or demo.bundle_status()["available"]
        return seed

    return await db_run(_status)


@router.post("/reset-demo")
async def reset_demo_route():
    """Réinitialise la démo depuis demo_seed : vide tout, recopie les fichiers,
    6 avis en boîte, les autres arrivent et passent dans la vraie file d'extraction."""
    from fastapi import HTTPException
    from app import demo, worker
    from app.routes import sources as sources_routes

    if demo.reset_progress()["running"]:
        raise HTTPException(status_code=409, detail="Une réinitialisation est déjà en cours")
    seed = await db_run(demo.seed_status)
    bundle = await db_run(demo.bundle_status)
    # Whenever the demo set shipped with the app is available, the reset ALWAYS reloads it, extractions
    # included, without any AI reading: the demo is identical after every reset (staging and production).
    if bundle["available"]:
        await db_run(demo.load_bundle_into_seed)
        result = await db_run(demo.reset_from_snapshot)
        sources_routes._last_sync.clear()
        return {"ok": True, "arrived": result["arrived"], "in_box": result["in_box"], "instant": True}

    # No shipped demo set (should not happen): fall back to the demo_seed folder and real readings.
    if not seed["ready"]:
        raise HTTPException(
            status_code=409,
            detail="Jeu de démo absent : joindre les 50 avis dans le chat du Studio",
        )
    result = await db_run(demo.reset_from_seed)
    sources_routes._last_sync.clear()
    for doc_id in sorted(result["ids"]):
        await worker.enqueue(doc_id)
    return {"ok": True, "arrived": result["arrived"], "in_box": result["in_box"]}


@router.get("/reset-demo/status")
async def reset_demo_status():
    """Progression de la réinitialisation : k / total lus."""
    from app import demo

    return await db_run(demo.reset_progress)


@router.post("/reprocess-controls")
async def reprocess_controls():
    """Re-apply controls.py to all 'done' documents without calling the AI again.

    Useful after a logic change: existing AI extractions are preserved, only
    the deterministic status/reason is recomputed.
    """
    from app import settings_store

    def _reprocess():
        return settings_store.recompute_all(settings_store.get_threshold())

    return await db_run(_reprocess)


@router.get("/blocking-reasons")
async def blocking_reasons():
    """Décompte des motifs de blocage pour diagnostic."""
    from app.database import Document, get_session, db_run
    from collections import Counter

    def _compute():
        with get_session() as session:
            docs = session.query(Document).filter(
                Document.doc_status == "bloquant"
            ).all()
            counter: Counter = Counter()
            for doc in docs:
                if doc.doc_status_reason:
                    for part in doc.doc_status_reason.split(" | "):
                        counter[part.strip()] += 1
            return {
                "total_bloquants": len(docs),
                "motifs": [
                    {"motif": motif, "count": count}
                    for motif, count in counter.most_common()
                ],
            }

    return await db_run(_compute)


@router.get("/diagnostic")
async def diagnostic():
    """Compare le statut extrait de chaque document traité avec le statut attendu.

    Les statuts attendus sont ceux spécifiés pour le jeu de test de 50 arrêts.
    Retourne :
    - La table complète (doc_id, statut_obtenu, statut_attendu, ok) pour les 9 documents cibles.
    - La liste des documents sans anomalie attendue qui sont quand même à vérifier, avec le motif.
    """
    from app.database import Document, ExtractedField, get_session, db_run

    # Statuts attendus pour les 9 documents avec anomalie ou témoin.
    # "valide" signifie "non signalé" (aucune alerte attendue).
    EXPECTED: dict[str, str] = {
        "AAT_016": "bloquant",
        "AAT_017": "bloquant",
        "AAT_025": "valide",
        "AAT_026": "bloquant",
        "AAT_031": "bloquant",
        "AAT_032": "bloquant",
        "AAT_033": "bloquant",
        "AAT_040": "a_verifier",
        "AAT_048": "bloquant",
    }

    def _run():
        with get_session() as session:
            docs = session.query(Document).filter(Document.status == "done").all()

            # ── Table des 9 documents cibles ──────────────────────────────
            target_rows = []
            for aat_id, expected in EXPECTED.items():
                match = next(
                    (d for d in docs if aat_id in (d.filename or "")),
                    None,
                )
                if match:
                    obtained = match.doc_status or "?"
                    target_rows.append({
                        "doc_id":          aat_id,
                        "filename":        match.filename,
                        "statut_obtenu":   obtained,
                        "statut_attendu":  expected,
                        "ok":              obtained == expected,
                        "motif":           match.doc_status_reason or "",
                        "mode_saisie":     match.mode_saisie or "?",
                    })
                else:
                    target_rows.append({
                        "doc_id":          aat_id,
                        "filename":        None,
                        "statut_obtenu":   "non traité",
                        "statut_attendu":  expected,
                        "ok":              False,
                        "motif":           "Document introuvable dans la base",
                        "mode_saisie":     "?",
                    })

            # ── Documents sans anomalie attendue classés à vérifier ────────
            # On considère "sans anomalie" tout document dont l'id n'est pas
            # dans EXPECTED ou dont l'attendu est "valide".
            expected_valide_ids = {k for k, v in EXPECTED.items() if v == "valide"}
            target_non_valide_ids = {k for k in EXPECTED if k not in expected_valide_ids}

            false_positives = []
            for doc in docs:
                fname = doc.filename or ""
                # Is this document one of the known anomaly targets?
                is_target_anomaly = any(aat_id in fname for aat_id in target_non_valide_ids)
                if is_target_anomaly:
                    continue
                # Is it flagged when it shouldn't be?
                if doc.doc_status in ("a_verifier", "bloquant"):
                    false_positives.append({
                        "filename":       fname,
                        "statut_obtenu":  doc.doc_status,
                        "motif":          doc.doc_status_reason or "",
                        "mode_saisie":    doc.mode_saisie or "?",
                    })

            # ── Résumé ────────────────────────────────────────────────────
            n_correct = sum(1 for r in target_rows if r["ok"])
            total_docs = len(docs)
            bloquants  = sum(1 for d in docs if d.doc_status == "bloquant")
            a_verifier = sum(1 for d in docs if d.doc_status == "a_verifier")
            valides    = sum(1 for d in docs if d.doc_status == "valide")

            return {
                "resume": {
                    "total_documents":          total_docs,
                    "bloquants":                bloquants,
                    "a_verifier":               a_verifier,
                    "valides":                  valides,
                    "cibles_correctes":         n_correct,
                    "cibles_total":             len(EXPECTED),
                },
                "table_cibles":                 target_rows,
                "faux_positifs_a_verifier":     false_positives,
            }

    return await db_run(_run)


@router.get("/stats")
async def admin_stats():
    """Résumé rapide pour la page admin."""
    def _stats():
        with get_session() as session:
            docs = session.query(Document).filter(Document.status != "en_boite").count()
            fields = session.query(ExtractedField).count()
            actions = session.query(Action).count()
            exports = session.query(Export).count()

        # Taille du dossier uploads
        total_bytes = 0
        file_count = 0
        if os.path.isdir(UPLOAD_DIR):
            for fname in os.listdir(UPLOAD_DIR):
                fpath = os.path.join(UPLOAD_DIR, fname)
                try:
                    total_bytes += os.path.getsize(fpath)
                    file_count += 1
                except OSError:
                    pass

        return {
            "documents": docs,
            "extracted_fields": fields,
            "actions": actions,
            "exports": exports,
            "upload_files": file_count,
            "upload_size_mb": round(total_bytes / 1_048_576, 2),
        }

    return await db_run(_stats)
