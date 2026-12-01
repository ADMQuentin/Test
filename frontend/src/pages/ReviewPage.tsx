/**
 * ReviewPage — /revue/:id
 *
 * RGPD: the NIR is masked by default. The eye button traces ONE reveal in the
 * audit trail (POST /nir-reveal) and shows the number in this screen only.
 * The API never sends a non-15-digit NIR.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { SkeletonList } from '../components/Skeleton';
import { useLocation, useNavigate, useParams } from 'react-router-dom';
import {
  IconArrowLeft,
  IconArrowsMaximize,
  IconCheck,
  IconChevronDown,
  IconChevronLeft,
  IconChevronRight,
  IconCircleCheck,
  IconEye,
  IconEyeOff,
  IconFileText,
  IconMinus,
  IconPlus,
  IconRotateClockwise2,
  IconX,
} from '@tabler/icons-react';

// ── Types ──────────────────────────────────────────────────────────────────

type Field = {
  name: string;
  label: string;
  value: string | null;
  raw: string | null;
  confidence: number | null;
  confirmed: boolean;
  corrected: boolean;
  verified: boolean;
  verified_at: string | null;
  verified_by: string | null;
  bbox: number[] | null;
  needs_confirm: boolean;
  needs_check: boolean;
  failed: boolean;
  reason: string | null;
  empty: boolean;
  confirmable: boolean;
};

type Detail = {
  id: string;
  filename: string;
  status: string;
  doc_status: string | null;
  doc_status_reason: string;
  doc_reasons: string[];
  mode_saisie: string | null;
  salarie: string | null;
  type_avis: string | null;
  nir: string | null;
  nir_valid: boolean;
  nir_complete: boolean;
  nir_proposal: { value: string; formatted: string; position: number; read: string; proposed: string } | null;
  nir_to_regularize: boolean;
  blocked_by_control: boolean;
  has_scan: boolean;
  validated_at: string | null;
  rejected: boolean;
  read_seconds: number | null;
  threshold: number;
  zones_enabled: boolean;
  fields: Field[];
  to_confirm: number;
  verified_count: number;
  verified_total: number;
  can_validate: boolean;
  paie: {
    initial: { ref: string; debut: string | null; fin: string | null } | null;
    continuity: 'ok' | 'rupture' | null;
    envoi_48h: { ok: boolean; received: string; delay_days: number } | null;
    is_initial: boolean;
  };
  actions: { action_type: string; user: string; details: string; timestamp: string | null }[];
};

const GROUPS: { title: string; fields: string[] }[] = [
  { title: 'Salarié', fields: ['nom', 'prenom', 'nir'] },
  {
    title: 'Arrêt',
    fields: [
      'type_avis', 'date_prescription', 'date_debut', 'date_fin', 'sorties',
      'sorties_sans_restriction_a_partir', 'temps_partiel_therapeutique', 'accident_tiers',
    ],
  },
  { title: 'Prescripteur', fields: ['medecin', 'medecin_rpps', 'signature_medecin'] },
];

const ENUMS: Record<string, { value: string; label: string }[]> = {
  type_avis: [{ value: 'initial', label: 'Initial' }, { value: 'prolongation', label: 'Prolongation' }],
  sorties: [{ value: 'autorisees', label: 'Autorisées' }, { value: 'non_autorisees', label: 'Non autorisées' }],
  temps_partiel_therapeutique: [{ value: 'oui', label: 'Oui' }, { value: 'non', label: 'Non' }],
  accident_tiers: [{ value: 'oui', label: 'Oui' }, { value: 'non', label: 'Non' }],
  signature_medecin: [{ value: 'oui', label: 'Oui' }, { value: 'non', label: 'Non' }],
};
const DATE_FIELDS = new Set(['date_prescription', 'date_debut', 'date_fin', 'sorties_sans_restriction_a_partir']);

const REJECT_REASONS = ['Illisible', 'Incomplet', 'Pas un arrêt', "Demander l'original"];

// ── Helpers ────────────────────────────────────────────────────────────────

const p2 = (n: number) => String(n).padStart(2, '0');

function isoToFr(iso: string | null | undefined): string {
  const m = iso?.match(/^(\d{4})-(\d{2})-(\d{2})/);
  return m ? `${m[3]}/${m[2]}/${m[1]}` : iso || '';
}

function frToIso(text: string): string | null {
  const m = text.trim().match(/^(\d{1,2})[/.\- ](\d{1,2})[/.\- ](\d{2}|\d{4})$/);
  if (!m) return null;
  const y = m[3].length === 2 ? 2000 + +m[3] : +m[3];
  const iso = `${y}-${p2(+m[2])}-${p2(+m[1])}`;
  const d = new Date(`${iso}T00:00:00Z`);
  return Number.isNaN(d.getTime()) || d.toISOString().slice(0, 10) !== iso ? null : iso;
}

function fmtNIR(nir: string): string {
  const c = nir.replace(/\D/g, '');
  return c.length === 15
    ? `${c[0]} ${c.slice(1, 3)} ${c.slice(3, 5)} ${c.slice(5, 7)} ${c.slice(7, 10)} ${c.slice(10, 13)} ${c.slice(13)}`
    : '';
}

function maskNIR(nir: string | null): string {
  if (!nir) return '••••••••••';
  const c = nir.replace(/\D/g, '');
  return c.length === 15 ? `${c[0]} ${c.slice(1, 3)} ${c.slice(3, 5)} •• ••• ••• ${c.slice(13)}` : '••••••••••';
}

function normalizeName(raw: string | null): string {
  if (!raw) return 'Arrêt sans nom';
  const parts = raw.trim().split(/\s+/);
  if (parts.length === 1) return parts[0].toUpperCase();
  const nom = parts[parts.length - 1].toUpperCase();
  const prenom = parts.slice(0, -1).map(p => p.charAt(0).toUpperCase() + p.slice(1).toLowerCase()).join(' ');
  return `${nom} ${prenom}`;
}

function displayValue(f: Field): string {
  if (DATE_FIELDS.has(f.name)) return isoToFr(f.value);
  return f.value ?? '';
}

function daysBetween(a?: string | null, b?: string | null): number | null {
  if (!a || !b) return null;
  const ta = Date.parse(`${a}T00:00:00Z`);
  const tb = Date.parse(`${b}T00:00:00Z`);
  return Number.isNaN(ta) || Number.isNaN(tb) ? null : Math.round((tb - ta) / 86400000) + 1;
}

function fmtWhen(iso: string | null): string {
  if (!iso) return '—';
  const d = new Date(iso);
  return `${p2(d.getDate())}/${p2(d.getMonth() + 1)} à ${p2(d.getHours())}:${p2(d.getMinutes())}`;
}

function StatusPill({ status }: { status: string | null }) {
  if (status === 'valide') return <span className="status-valide">Validé</span>;
  if (status === 'a_verifier') return <span className="status-a-verifier">À vérifier</span>;
  if (status === 'bloquant') return <span className="status-bloquant">Bloquant</span>;
  if (status === 'rejete') return <span className="status-attente">Rejeté</span>;
  return null;
}

function docPriority(s: string | null): number {
  return s === 'bloquant' ? 0 : s === 'a_verifier' ? 1 : 2;
}

// ── Page ───────────────────────────────────────────────────────────────────

export default function ReviewPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const location = useLocation();
  const scopeState = location.state as { ids?: string[]; source?: 'selection' | 'queue' } | null;
  const scopeIds = scopeState?.ids;
  const scopeSource = scopeState?.source;

  const [detail, setDetail] = useState<Detail | null>(null);
  const [loading, setLoading] = useState(true);
  const [queue, setQueue] = useState<string[]>([]);
  const [fromSelection, setFromSelection] = useState(false);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [selected, setSelected] = useState<string | null>(null);
  const [nirRevealed, setNirRevealed] = useState(false);
  const [nirDraft, setNirDraft] = useState('');
  const [actionError, setActionError] = useState('');
  const [busy, setBusy] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [rejectOpen, setRejectOpen] = useState(false);
  const [rejectReason, setRejectReason] = useState(REJECT_REASONS[0]);

  // Scan viewer
  const [zoom, setZoom] = useState(1);
  const [fitZoom, setFitZoom] = useState(1);
  const [rotation, setRotation] = useState(0);
  const [offset, setOffset] = useState({ x: 0, y: 0 });
  const [dragging, setDragging] = useState(false);
  const [zonesOn, setZonesOn] = useState(true);
  const viewportRef = useRef<HTMLDivElement>(null);
  const imgRef = useRef<HTMLImageElement>(null);
  const dragRef = useRef<{ mx: number; my: number; ox: number; oy: number; moved: boolean } | null>(null);

  const inputRefs = useRef<Record<string, HTMLElement | null>>({});
  const nirTraced = useRef(false);
  const lastError = useRef('');
  const detailRef = useRef<Detail | null>(null);
  const draftsRef = useRef(drafts);
  const nirRef = useRef({ revealed: false, draft: '' });
  const selectedRef = useRef<string | null>(null);
  detailRef.current = detail;
  draftsRef.current = drafts;
  nirRef.current = { revealed: nirRevealed, draft: nirDraft };
  selectedRef.current = selected;

  // ── Load ─────────────────────────────────────────────────────────────────
  const applyDetail = useCallback((d: Detail) => {
    setDetail(d);
    const next: Record<string, string> = {};
    for (const f of d.fields) next[f.name] = displayValue(f);
    setDrafts(next);
  }, []);

  useEffect(() => {
    if (!id) return;
    let cancelled = false;
    setLoading(true);
    setNirRevealed(false);
    setNirDraft('');
    nirTraced.current = false;
    setFieldErrors({});
    setActionError('');
    setHistoryOpen(false);
    setRejectOpen(false);
    fetch(`/api/documents/${id}/detail`)
      .then(r => (r.ok ? r.json() : null))
      .then((d: Detail | null) => {
        if (cancelled) return;
        if (d) {
          applyDetail(d);
          setZonesOn(true);
          // Cursor on the first field to confirm
          const order = GROUPS.flatMap(g => g.fields);
          const first = order.find(n => d.fields.find(f => f.name === n)?.needs_confirm);
          setSelected(first ?? null);
          if (first) setTimeout(() => inputRefs.current[first]?.focus(), 60);
        } else {
          setDetail(null);
        }
        setLoading(false);
      })
      .catch(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [id, applyDetail]);

  // Queue: the selection we come from, or the "à vérifier" queue
  useEffect(() => {
    if (scopeIds && scopeIds.length > 0) {
      setQueue(scopeIds);
      setFromSelection(scopeSource === 'selection');
      return;
    }
    setFromSelection(false);
    fetch('/api/documents')
      .then(r => (r.ok ? r.json() : null))
      .then(data => {
        if (!data?.documents) return;
        const q = (data.documents as { id: string; status: string; doc_status: string | null; filename: string }[])
          .filter(d => d.status === 'done' && (d.doc_status === 'bloquant' || d.doc_status === 'a_verifier'))
          .sort((a, b) => docPriority(a.doc_status) - docPriority(b.doc_status) || a.filename.localeCompare(b.filename))
          .map(d => d.id);
        setQueue(prev => (prev.length > 0 && prev.includes(id ?? '') ? prev : q));
      })
      .catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scopeIds, id]);

  const idx = queue.indexOf(id ?? '');
  const prevId = idx > 0 ? queue[idx - 1] : null;
  const nextId = idx >= 0 ? queue[idx + 1] ?? null : queue[0] ?? null;

  const goTo = useCallback((target: string | null) => {
    if (!target) { navigate('/file'); return; }
    navigate(`/revue/${target}`, { state: { ids: queue, source: fromSelection ? 'selection' : 'queue' } });
  }, [navigate, queue, fromSelection]);

  // ── Scan viewer ──────────────────────────────────────────────────────────
  const fit = useCallback((natW?: number, natH?: number) => {
    const vp = viewportRef.current;
    const img = imgRef.current;
    if (!vp || !img) return;
    const nw = natW ?? img.naturalWidth;
    const nh = natH ?? img.naturalHeight;
    if (!nw || !nh) return;
    const availW = vp.clientWidth - 40;
    const availH = vp.clientHeight - 56;
    const baseW = availW;
    const baseH = (availW * nh) / nw;
    const rotated = rotation % 180 !== 0;
    const dispW = rotated ? baseH : baseW;
    const dispH = rotated ? baseW : baseH;
    const z = Math.max(0.2, Math.min(1, availW / dispW, availH / dispH));
    setFitZoom(z);
    setZoom(z);
    setOffset({ x: 0, y: 0 });
  }, [rotation]);

  useEffect(() => {
    const vp = viewportRef.current;
    if (!vp) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      setZoom(z => Math.min(5, Math.max(0.2, z * (e.deltaY < 0 ? 1.1 : 0.9))));
    };
    vp.addEventListener('wheel', onWheel, { passive: false });
    return () => vp.removeEventListener('wheel', onWheel);
  }, [detail?.id, detail?.has_scan]);

  useEffect(() => {
    const move = (e: MouseEvent) => {
      const d = dragRef.current;
      if (!d) return;
      const dx = e.clientX - d.mx;
      const dy = e.clientY - d.my;
      if (Math.abs(dx) + Math.abs(dy) > 4) d.moved = true;
      setOffset({ x: d.ox + dx, y: d.oy + dy });
    };
    const up = () => { dragRef.current = null; setDragging(false); };
    window.addEventListener('mousemove', move);
    window.addEventListener('mouseup', up);
    return () => {
      window.removeEventListener('mousemove', move);
      window.removeEventListener('mouseup', up);
    };
  }, []);

  // Scroll the scan to the selected field when zoomed in
  useEffect(() => {
    const f = detail?.fields.find(x => x.name === selected);
    const img = imgRef.current;
    if (!f?.bbox || !img) return;
    if (zoom <= fitZoom * 1.05) { setOffset({ x: 0, y: 0 }); return; }
    const [x, y, w, h] = f.bbox;
    const px = (x + w / 2 - 0.5) * img.offsetWidth;
    const py = (y + h / 2 - 0.5) * img.offsetHeight;
    const th = (rotation * Math.PI) / 180;
    const rx = (px * Math.cos(th) - py * Math.sin(th)) * zoom;
    const ry = (px * Math.sin(th) + py * Math.cos(th)) * zoom;
    setOffset({ x: -rx, y: -ry });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected]);

  function selectField(name: string) {
    setSelected(name);
    const el = inputRefs.current[name];
    if (el) {
      el.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    }
  }

  // ── Field actions ────────────────────────────────────────────────────────
  async function send(url: string, method: string, body?: unknown): Promise<Detail | null> {
    try {
      const r = await fetch(url, {
        method,
        headers: body !== undefined ? { 'Content-Type': 'application/json' } : undefined,
        body: body !== undefined ? JSON.stringify(body) : undefined,
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) {
        lastError.current = typeof data.detail === 'string' ? data.detail : `Erreur ${r.status}`;
        setActionError(lastError.current);
        return null;
      }
      return data as Detail;
    } catch (e) {
      setActionError(String(e));
      return null;
    }
  }

  /** Save a field if its draft differs from the stored value. Returns the latest detail. */
  async function commitField(name: string, override?: string): Promise<Detail | null> {
    const d = detailRef.current;
    const f = d?.fields.find(x => x.name === name);
    if (!d || !f) return d;
    let draft = override ?? draftsRef.current[name] ?? '';
    if (name === 'nir') {
      if (!nirRef.current.revealed) return d;
      draft = nirRef.current.draft.replace(/\D/g, '');
      if (draft === (d.nir ?? '')) return d;
      if (draft === '' ) return d;
    } else if (draft === displayValue(f)) {
      return d;
    }
    let value = draft;
    if (DATE_FIELDS.has(name)) {
      const iso = draft.trim() === '' ? '' : frToIso(draft);
      if (iso === null) {
        setFieldErrors(prev => ({ ...prev, [name]: 'Date attendue au format JJ/MM/AAAA' }));
        return d;
      }
      value = iso;
    }
    setFieldErrors(prev => ({ ...prev, [name]: '' }));
    setActionError('');
    const updated = await send(`/api/documents/${d.id}/fields/${name}`, 'PATCH', { value });
    if (updated) { applyDetail(updated); return updated; }
    // Keep the reason next to the field (e.g. invalid NIR key) rather than only in the action bar.
    setFieldErrors(prev => ({ ...prev, [name]: lastError.current }));
    setActionError('');
    return d;
  }

  /** Fill the NIR field with the proposed correction. The box stays for the manager to tick after comparing with the scan. */
  async function applyProposal() {
    const d = detailRef.current;
    if (!d?.nir_proposal) return;
    setActionError('');
    const updated = await send(`/api/documents/${d.id}/fields/nir`, 'PATCH', { value: d.nir_proposal.value, verify: false });
    if (updated) { setNirRevealed(false); setNirDraft(''); applyDetail(updated); }
  }

  /** Tick / untick the « vérifié » box of a field (saved server-side and traced). */
  async function toggleVerify(name: string, verified: boolean) {
    const d = detailRef.current;
    if (!d) return;
    setActionError('');
    const updated = await send(`/api/documents/${d.id}/fields/${name}/verify`, 'PUT', { verified });
    if (updated) applyDetail(updated);
  }

  async function revealNIR() {
    const d = detailRef.current;
    if (!d) return;
    if (nirRevealed) { setNirRevealed(false); return; }
    if (!nirTraced.current) {
      nirTraced.current = true;
      await fetch(`/api/documents/${d.id}/nir-reveal`, { method: 'POST' }).catch(() => {});
    }
    setNirDraft(d.nir ? fmtNIR(d.nir) : '');
    setNirRevealed(true);
    setTimeout(() => inputRefs.current['nir']?.focus(), 30);
  }

  const validate = useCallback(async () => {
    const d = detailRef.current;
    if (!d || busy) return;
    setBusy(true);
    setActionError('');
    const updated = await send(`/api/documents/${d.id}/validate`, 'POST');
    if (updated) applyDetail(updated);
    setBusy(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [busy, applyDetail]);

  async function undo() {
    const d = detailRef.current;
    if (!d) return;
    setActionError('');
    const updated = await send(`/api/documents/${d.id}/undo`, 'POST');
    if (updated) applyDetail(updated);
  }

  async function confirmReject() {
    const d = detailRef.current;
    if (!d) return;
    setBusy(true);
    const r = await fetch('/api/documents/reject', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ids: [d.id], reason: rejectReason.toLowerCase() }),
    }).catch(() => null);
    if (r && r.ok) {
      const fresh = await fetch(`/api/documents/${d.id}/detail`).then(x => (x.ok ? x.json() : null)).catch(() => null);
      if (fresh) applyDetail(fresh);
      setRejectOpen(false);
    } else {
      setActionError('Le rejet a échoué');
    }
    setBusy(false);
  }

  // ── Keyboard: Entrée valide, Échap revient à la file ────────────────────
  useEffect(() => {
    const onKey = async (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        if (rejectOpen) { setRejectOpen(false); return; }
        navigate('/file');
        return;
      }
      if (e.key !== 'Enter' || rejectOpen) return;
      const target = e.target as HTMLElement;
      if (target.tagName === 'BUTTON' && !target.classList.contains('seg-btn')) return;
      e.preventDefault();
      const d = detailRef.current;
      if (!d) return;
      if (d.validated_at) { goTo(nextId); return; }
      let latest: Detail | null = d;
      const active = selectedRef.current;
      if (active) latest = await commitField(active);
      if (latest?.can_validate) validate();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rejectOpen, nextId, validate, goTo]);

  // ── Render ───────────────────────────────────────────────────────────────
  if (loading) {
    return (
      <div style={{ padding: '24px 0' }}><SkeletonList rows={6} label="Chargement de l'arrêt" /></div>
    );
  }

  if (!detail) {
    return (
      <div className="card-white" style={{ maxWidth: 560, margin: '48px auto', textAlign: 'center', padding: '48px 24px' }}>
        <div style={{ width: 72, height: 72, borderRadius: '50%', background: 'var(--violet-50)', color: 'var(--violet-600)', display: 'inline-flex', alignItems: 'center', justifyContent: 'center', marginBottom: 16 }}>
          <IconFileText size={32} stroke={1.5} />
        </div>
        <h2 style={{ marginBottom: 8 }}>Arrêt <strong>introuvable</strong></h2>
        <p style={{ color: 'var(--navy-500)', marginBottom: 24 }}>Cet arrêt n'existe pas ou n'est pas encore arrivé.</p>
        <button className="btn-primary" onClick={() => navigate('/file')}>
          <IconArrowLeft size={20} stroke={1.5} />
          Retour à la file
        </button>
      </div>
    );
  }

  const name = normalizeName(detail.salarie);
  const nature = detail.type_avis === 'initial' ? 'initial' : detail.type_avis === 'prolongation' ? 'prolongation' : null;
  const fieldByName = new Map(detail.fields.map(f => [f.name, f]));
  const modeLabel = detail.mode_saisie === 'manuscrit' ? 'Manuscrit' : detail.mode_saisie === 'imprime' ? 'Imprimé' : '—';
  const days = daysBetween(fieldByName.get('date_debut')?.value, fieldByName.get('date_fin')?.value);
  const validated = !!detail.validated_at;
  const locked = validated || detail.rejected;
  const rejectedMotif = detail.doc_status_reason.replace(/^Rejeté\s*:\s*/i, '');
  const showZones = detail.zones_enabled && detail.has_scan;
  const queueLabel = fromSelection ? 'sélectionnés' : 'à vérifier';

  return (
    <div>
      {/* ── Haut de page ───────────────────────────────────────────── */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', gap: 16, flexWrap: 'wrap', marginBottom: 20 }}>
        <div>
          <button
            type="button"
            onClick={() => navigate('/file')}
            style={{ display: 'inline-flex', alignItems: 'center', gap: 6, background: 'none', border: 'none', padding: 0, cursor: 'pointer', color: 'var(--violet-600)', fontSize: 15, fontWeight: 700, marginBottom: 14 }}
          >
            <IconArrowLeft size={20} stroke={1.5} />
            Retour à la file
          </button>
          <span className="hrp-surtitre" style={{ marginBottom: 8 }}>Revue d'un arrêt · {detail.filename}</span>
          <div style={{ display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap' }}>
            <h1 style={{ fontSize: 34, margin: 0 }}>
              {name}{nature && <> · <strong>{nature}</strong></>}
            </h1>
            <StatusPill status={detail.doc_status} />
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 14, background: '#fff', border: '1px solid var(--navy-200)', borderRadius: 100, padding: '6px 6px 6px 20px' }}>
          <span style={{ fontSize: 15, color: 'var(--navy-700)', fontVariantNumeric: 'tabular-nums' }}>
            {idx >= 0
              ? <>Arrêt <b>{idx + 1}</b> sur {queue.length} {queueLabel}</>
              : <>{queue.length} {queueLabel}</>}
          </span>
          <button type="button" className="round-btn round-btn-lg" onClick={() => prevId && goTo(prevId)} disabled={!prevId} aria-label="Arrêt précédent">
            <IconChevronLeft size={20} stroke={1.5} />
          </button>
          <button type="button" className="round-btn round-btn-lg round-btn-primary" onClick={() => nextId && goTo(nextId)} disabled={!nextId} aria-label="Arrêt suivant">
            <IconChevronRight size={20} stroke={1.5} />
          </button>
        </div>
      </div>

      {/* ── Bandeau d'action ───────────────────────────────────────── */}
      {(validated || detail.rejected) && (
        <div
          role="status"
          style={{ background: 'var(--navy-900)', color: '#fff', borderRadius: 12, padding: '14px 20px', display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap', marginBottom: 20 }}
        >
          <IconCircleCheck size={24} stroke={1.5} style={{ color: 'var(--success-on-dark)', flex: '0 0 auto' }} />
          <p style={{ flex: 1, minWidth: 220, fontSize: 15 }}>
            {validated
              ? (detail.verified_total > 0
                  ? <>Cerfa {detail.filename.replace(/\.[^.]+$/, '')} validé : {detail.verified_total} champ{detail.verified_total > 1 ? 's' : ''} à faible certitude vérifié{detail.verified_total > 1 ? 's' : ''} par GP, tracés dans l'historique.</>
                  : <>Cerfa {detail.filename.replace(/\.[^.]+$/, '')} validé : lecture fiable, aucun champ à vérifier.</>)
              : <>Arrêt rejeté : {rejectedMotif}.</>}
          </p>
          <button type="button" onClick={undo} style={{ background: 'none', border: 'none', color: 'var(--violet-200)', fontWeight: 700, fontSize: 15, cursor: 'pointer' }}>
            Annuler
          </button>
          <button type="button" onClick={() => goTo(nextId)} style={{ background: 'none', border: 'none', color: '#fff', fontWeight: 700, fontSize: 15, cursor: 'pointer' }}>
            Arrêt suivant →
          </button>
        </div>
      )}

      <div className="review-cols">
        {/* ── Carte Scan ────────────────────────────────────────────── */}
        <div className="review-left">
          <div className="card-white" style={{ padding: 0, overflow: 'hidden' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '10px 14px', borderBottom: '1px solid var(--navy-200)', flexWrap: 'wrap' }}>
              <button type="button" className="round-btn" aria-label="Réduire" onClick={() => setZoom(z => Math.max(0.2, z / 1.2))}>
                <IconMinus size={16} stroke={1.5} />
              </button>
              <span style={{ minWidth: 48, textAlign: 'center', fontSize: 13, fontWeight: 700, fontVariantNumeric: 'tabular-nums' }}>
                {Math.round(zoom * 100)} %
              </span>
              <button type="button" className="round-btn" aria-label="Agrandir" onClick={() => setZoom(z => Math.min(5, z * 1.2))}>
                <IconPlus size={16} stroke={1.5} />
              </button>
              <button type="button" className="round-btn" aria-label="Rotation" onClick={() => setRotation(r => (r + 90) % 360)}>
                <IconRotateClockwise2 size={16} stroke={1.5} />
              </button>
              <button
                type="button"
                onClick={() => fit()}
                style={{ display: 'inline-flex', alignItems: 'center', gap: 6, height: 36, padding: '0 14px', borderRadius: 100, border: 'none', background: 'var(--navy-50)', color: 'var(--navy-900)', fontSize: 14, fontWeight: 600, cursor: 'pointer' }}
              >
                <IconArrowsMaximize size={16} stroke={1.5} />
                Ajuster
              </button>
              <span style={{ fontSize: 13, color: 'var(--navy-500)', marginLeft: 6 }}>Page 1 / 1 · {modeLabel}</span>
              {showZones && (
                <label style={{ marginLeft: 'auto', display: 'inline-flex', alignItems: 'center', gap: 10, fontSize: 14, fontWeight: 600, color: 'var(--navy-700)' }}>
                  Zones lues
                  <button
                    type="button"
                    role="switch"
                    aria-checked={zonesOn}
                    aria-label="Zones lues"
                    className={`switch${zonesOn ? ' is-on' : ''}`}
                    onClick={() => setZonesOn(v => !v)}
                  />
                </label>
              )}
            </div>

            {detail.has_scan ? (
              <div
                ref={viewportRef}
                onMouseDown={e => {
                  dragRef.current = { mx: e.clientX, my: e.clientY, ox: offset.x, oy: offset.y, moved: false };
                  setDragging(true);
                  e.preventDefault();
                }}
                style={{
                  background: 'var(--navy-100)', padding: '28px 20px', height: 'min(860px, 78vh)', minHeight: 420,
                  overflow: 'hidden', display: 'flex', alignItems: 'center', justifyContent: 'center',
                  cursor: dragging ? 'grabbing' : 'grab', userSelect: 'none',
                }}
              >
                <div
                  style={{
                    position: 'relative', width: '100%', flex: '0 0 auto',
                    transform: `translate(${offset.x}px, ${offset.y}px) rotate(${rotation}deg) scale(${zoom})`,
                    transformOrigin: 'center center',
                    transition: dragging ? 'none' : 'transform 250ms var(--ease)',
                  }}
                >
                  <img
                    ref={imgRef}
                    src={`/api/documents/${detail.id}/scan`}
                    alt="Scan de l'arrêt"
                    draggable={false}
                    onLoad={e => fit(e.currentTarget.naturalWidth, e.currentTarget.naturalHeight)}
                    style={{ display: 'block', width: '100%', height: 'auto', boxShadow: 'var(--shadow-raised)', background: '#fff' }}
                  />
                  {showZones && zonesOn && detail.fields.filter(f => f.bbox).map(f => {
                    const [x, y, w, h] = f.bbox as number[];
                    const isSel = selected === f.name;
                    const isMid = f.needs_confirm || f.failed;
                    return (
                      <div
                        key={f.name}
                        title={f.label}
                        onClick={() => { if (!dragRef.current?.moved) selectField(f.name); }}
                        style={{
                          position: 'absolute', left: `${x * 100}%`, top: `${y * 100}%`,
                          width: `${w * 100}%`, height: `${h * 100}%`, boxSizing: 'border-box', cursor: 'pointer',
                          border: isSel ? '2px solid var(--violet-600)' : `${1.5}px dashed ${isMid ? 'var(--read-mid)' : 'var(--violet-300)'}`,
                          background: isSel ? 'var(--zone-sel-bg)' : isMid ? 'var(--zone-mid-bg)' : 'transparent',
                          borderRadius: 3,
                        }}
                      />
                    );
                  })}
                </div>
              </div>
            ) : (
              <div style={{ height: 320, background: 'var(--navy-100)', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 10, color: 'var(--navy-500)' }}>
                <IconFileText size={40} stroke={1.5} />
                Scan non disponible
              </div>
            )}
          </div>
        </div>

        {/* ── Carte Données extraites ───────────────────────────────── */}
        <div className="review-right">
          <div className="card-white" style={{ padding: 0, display: 'flex', flexDirection: 'column', minHeight: 0, flex: 1 }}>
            <div style={{ padding: '20px 20px 14px', borderBottom: '1px solid var(--navy-200)' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 10 }}>
                <h3 style={{ fontSize: 20, margin: 0 }}>Données extraites</h3>
                {detail.to_confirm > 0
                  ? <span className="status-a-verifier">{detail.to_confirm} champ{detail.to_confirm > 1 ? 's' : ''} à confirmer</span>
                  : <span className="status-valide">Tout est vérifié</span>}
              </div>
              <p style={{ fontSize: 13, color: 'var(--navy-500)', marginTop: 6 }}>
                Lu par Understand AI{detail.read_seconds != null ? ` en ${detail.read_seconds} s` : ''} · cliquez un champ pour le voir sur le scan
              </p>
            </div>

            <div style={{ overflowY: 'auto', padding: '16px 20px', flex: 1, minHeight: 0 }}>
              {detail.doc_reasons.length > 0 && (
                <div
                  style={{
                    marginBottom: 16, padding: '12px 14px', borderRadius: 12, fontSize: 13, lineHeight: 1.5,
                    background: detail.doc_status === 'bloquant' ? 'var(--st-bloquant-bg)' : 'var(--st-verifier-bg)',
                    color: detail.doc_status === 'bloquant' ? 'var(--st-bloquant-fg)' : 'var(--st-verifier-fg)',
                  }}
                >
                  {detail.doc_reasons.map((r, i) => <p key={i} style={{ fontWeight: 600 }}>{r}</p>)}
                </div>
              )}

              {GROUPS.map(group => {
                const list = group.fields.map(n => fieldByName.get(n)).filter((f): f is Field => !!f);
                if (list.length === 0) return null;
                return (
                  <div key={group.title} style={{ marginBottom: 20 }}>
                    <span className="hrp-surtitre" style={{ marginBottom: 10 }}>{group.title}</span>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                      {list.map(f => {
                        const isNir = f.name === 'nir';
                        const isSel = selected === f.name;
                        const done = f.confirmed || f.corrected;
                        const low = f.confidence != null && f.confidence < detail.threshold;
                        const enumOpts = ENUMS[f.name];
                        const err = fieldErrors[f.name];
                        const inputClass = `review-input${f.needs_confirm ? ' is-confirm' : ''}${f.failed ? ' is-failed' : ''}${isSel ? ' is-selected' : ''}`;
                        return (
                          <div key={f.name} style={{ display: 'flex', gap: 6, alignItems: 'flex-start' }}>
                            {f.needs_check ? (
                              <button
                                type="button"
                                role="checkbox"
                                aria-checked={f.verified}
                                aria-label={isNir && detail.nir_complete && !detail.nir_valid ? "Je confirme le NIR tel qu'écrit sur le scan" : `${f.verified ? 'Décocher' : 'Cocher'} : ${f.label} vérifié`}
                                className="check-zone"
                                style={{ marginTop: -10, marginLeft: -10, cursor: locked ? 'default' : 'pointer' }}
                                disabled={locked}
                                onClick={() => toggleVerify(f.name, !f.verified)}
                              >
                                <span className={`check-box${f.verified ? ' is-on is-green' : ''}`}>
                                  {f.verified && <IconCheck size={13} stroke={1.5} />}
                                </span>
                              </button>
                            ) : (
                              <span aria-hidden="true" style={{ flex: '0 0 34px' }} />
                            )}
                            <div style={{ flex: 1, minWidth: 0 }}>
                            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
                              <label style={{ fontSize: 14, fontWeight: 600, color: 'var(--navy-900)' }} onClick={() => selectField(f.name)}>
                                {f.label}
                              </label>
                              {done
                                ? <span className="status-valide">{f.corrected ? 'Corrigé' : 'Confirmé'}</span>
                                : f.confidence != null
                                  ? <span className={low ? 'status-a-verifier' : 'status-valide'}>{Math.round(f.confidence * 100)} %</span>
                                  : null}
                            </div>

                            {isNir ? (
                            (() => {
                              // NIR absent or key invalid: empty, directly editable field. Typing counts as a clear display (traced).
                              const toEnter = !detail.nir_complete && !f.corrected;
                              const editable = nirRevealed || toEnter;
                              return (
                                <>
                                  <div style={{ position: 'relative' }}>
                                    <input
                                      ref={el => { inputRefs.current.nir = el; }}
                                      className={inputClass}
                                      style={{ paddingRight: 48, fontVariantNumeric: 'tabular-nums', letterSpacing: editable ? '0.03em' : undefined }}
                                      readOnly={!editable}
                                      value={editable ? nirDraft : maskNIR(detail.nir)}
                                      placeholder={editable ? '15 chiffres' : undefined}
                                      inputMode="numeric"
                                      autoComplete="off"
                                      onFocus={() => setSelected('nir')}
                                      onChange={e => {
                                        if (!nirTraced.current) {
                                          nirTraced.current = true;
                                          fetch(`/api/documents/${detail.id}/nir-reveal`, { method: 'POST' }).catch(() => {});
                                        }
                                        if (!nirRef.current.revealed) setNirRevealed(true);
                                        setNirDraft(e.target.value);
                                      }}
                                      onBlur={() => { if (nirRef.current.revealed) commitField('nir'); }}
                                      disabled={locked}
                                    />
                                    {(detail.nir || !toEnter) && (
                                      <button
                                        type="button"
                                        onClick={revealNIR}
                                        aria-label={nirRevealed ? 'Masquer le NIR' : 'Afficher le NIR'}
                                        title={nirRevealed ? 'Masquer' : 'Afficher (tracé dans l\'historique)'}
                                        style={{ position: 'absolute', right: 6, top: 6, width: 32, height: 32, borderRadius: '50%', border: 'none', background: 'var(--navy-50)', color: 'var(--navy-700)', cursor: 'pointer', display: 'flex', alignItems: 'center', justifyContent: 'center' }}
                                      >
                                        {nirRevealed ? <IconEyeOff size={18} stroke={1.5} /> : <IconEye size={18} stroke={1.5} />}
                                      </button>
                                    )}
                                  </div>
                                  {toEnter && !locked && (
                                    <p style={{ fontSize: 13, color: 'var(--navy-500)', marginTop: 6 }}>
                                      Saisissez les 15 chiffres lus sur le scan
                                    </p>
                                  )}
                                  {detail.nir_proposal && !f.corrected && !locked && (
                                    <div style={{ marginTop: 8, padding: '10px 12px', borderRadius: 12, background: 'var(--violet-50)', fontSize: 13, color: 'var(--navy-900)' }}>
                                      <p>
                                        Proposition de correction : <b style={{ fontVariantNumeric: 'tabular-nums' }}>{detail.nir_proposal.formatted}</b>
                                        {' '}(chiffre {detail.nir_proposal.position} lu {detail.nir_proposal.read}, probablement {detail.nir_proposal.proposed})
                                      </p>
                                      <button type="button" className="btn-confirm-sm" style={{ marginTop: 8 }} onClick={applyProposal}>
                                        Appliquer la correction
                                      </button>
                                    </div>
                                  )}
                                  {detail.nir_complete && !detail.nir_valid && !f.corrected && !locked && (
                                    <button
                                      type="button"
                                      onClick={() => toggleVerify('nir', !f.verified)}
                                      style={{ marginTop: 8, background: 'none', border: 'none', padding: 0, cursor: 'pointer', textAlign: 'left', fontSize: 13, fontWeight: 700, color: 'var(--violet-700)', textDecoration: 'underline' }}
                                    >
                                      Je confirme le NIR tel qu'écrit sur le scan{f.verified ? ' (confirmé)' : ''}
                                    </button>
                                  )}
                                  {detail.nir_to_regularize && (
                                    <p style={{ fontSize: 12, fontWeight: 700, color: 'var(--st-verifier-fg)', marginTop: 6 }}>
                                      NIR à régulariser : clé invalide, confirmé tel qu'écrit sur le scan
                                    </p>
                                  )}
                                </>
                              );
                            })()
                            ) : enumOpts ? (
                              <div className={`seg${f.needs_confirm ? ' is-confirm' : ''}${isSel ? ' is-selected' : ''}`}>
                                {enumOpts.map(o => (
                                  <button
                                    key={o.value}
                                    type="button"
                                    className={`seg-btn${f.value === o.value ? ' is-on' : ''}`}
                                    ref={el => { if (f.value === o.value || (!f.value && o === enumOpts[0])) inputRefs.current[f.name] = el; }}
                                    disabled={locked}
                                    onFocus={() => setSelected(f.name)}
                                    onClick={() => { setSelected(f.name); commitField(f.name, o.value); }}
                                  >
                                    {o.label}
                                  </button>
                                ))}
                              </div>
                            ) : (
                              <input
                                ref={el => { inputRefs.current[f.name] = el; }}
                                className={inputClass}
                                value={drafts[f.name] ?? ''}
                                placeholder={DATE_FIELDS.has(f.name) ? 'JJ/MM/AAAA' : undefined}
                                onFocus={() => setSelected(f.name)}
                                onChange={e => setDrafts(prev => ({ ...prev, [f.name]: e.target.value }))}
                                onBlur={() => commitField(f.name)}
                                disabled={locked}
                              />
                            )}

                            {err && <p style={{ fontSize: 13, color: 'var(--st-bloquant-fg)', marginTop: 6 }}>{err}</p>}
                            {f.failed && f.reason && (
                              <p style={{ fontSize: 13, color: 'var(--st-bloquant-fg)', marginTop: 6 }}>{f.reason}</p>
                            )}
                            {f.needs_confirm && !f.failed && (
                              <div style={{ marginTop: 6 }}>
                                <p style={{ fontSize: 13, color: 'var(--st-verifier-fg)', lineHeight: 1.45 }}>
                                  {detail.mode_saisie === 'manuscrit' ? 'Manuscrit' : 'Imprimé'}
                                  {f.raw && !isNir ? `, lu « ${f.raw} »` : ''}
                                  {f.reason ? ` : ${f.reason}` : ''}
                                </p>
                              </div>
                            )}
                            {f.verified && f.verified_at && (
                              <p style={{ fontSize: 12, color: 'var(--st-valide-fg)', marginTop: 6, fontWeight: 600 }}>
                                Vérifié par {f.verified_by === 'Gestionnaire paie' ? 'GP' : f.verified_by} à {new Date(f.verified_at).toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' })}
                              </p>
                            )}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                );
              })}

              {/* Pour la paie */}
              <div style={{ background: 'var(--navy-50)', borderRadius: 12, padding: 16, marginBottom: 16 }}>
                <span className="hrp-surtitre" style={{ color: 'var(--navy-500)', marginBottom: 10 }}>Pour la paie</span>
                {[
                  {
                    label: "Jours d'arrêt",
                    node: days === null ? '—' : days < 0
                      ? <span style={{ color: 'var(--st-bloquant-fg)' }}>Fin avant début</span>
                      : `${days} j`,
                  },
                  {
                    label: 'Arrêt initial rattaché',
                    node: detail.paie.initial
                      ? `${detail.paie.initial.ref} · ${isoToFr(detail.paie.initial.debut).slice(0, 5)} → ${isoToFr(detail.paie.initial.fin)}`
                      : detail.paie.is_initial ? '—' : 'Non trouvé dans ce lot',
                  },
                  {
                    label: 'Continuité',
                    node: (() => {
                      const rupture = detail.doc_reasons.find(r => /rupture/i.test(r));
                      return detail.paie.continuity === 'rupture' || rupture
                        ? <span style={{ color: 'var(--st-bloquant-fg)' }}>{rupture ?? 'Rupture'}</span>
                        : <span style={{ color: 'var(--st-valide-fg)' }}>OK</span>;
                    })(),
                  },
                  {
                    label: 'Envoi sous 48 h',
                    node: detail.paie.envoi_48h
                      ? detail.paie.envoi_48h.ok
                        ? <span style={{ color: 'var(--st-valide-fg)' }}>Oui · reçu le {isoToFr(detail.paie.envoi_48h.received).slice(0, 5)}</span>
                        : <span style={{ color: 'var(--st-verifier-fg)' }}>Non · reçu le {isoToFr(detail.paie.envoi_48h.received).slice(0, 5)}</span>
                      : '—',
                  },
                ].map(row => (
                  <div key={row.label} style={{ display: 'flex', justifyContent: 'space-between', gap: 12, fontSize: 14, padding: '5px 0' }}>
                    <span style={{ color: 'var(--navy-500)' }}>{row.label}</span>
                    <b style={{ textAlign: 'right', fontVariantNumeric: 'tabular-nums' }}>{row.node}</b>
                  </div>
                ))}
              </div>

              {/* Historique */}
              <button
                type="button"
                onClick={() => setHistoryOpen(o => !o)}
                aria-expanded={historyOpen}
                style={{ display: 'flex', alignItems: 'center', gap: 6, background: 'none', border: 'none', padding: 0, cursor: 'pointer', fontSize: 14, fontWeight: 700, color: 'var(--navy-900)' }}
              >
                <IconChevronDown size={18} stroke={1.5} style={{ transform: historyOpen ? 'none' : 'rotate(-90deg)', transition: 'transform 250ms var(--ease)' }} />
                Historique ({detail.actions.length})
              </button>
              {historyOpen && (
                <div style={{ marginTop: 10, display: 'flex', flexDirection: 'column', gap: 8 }}>
                  {detail.actions.length === 0 && <p style={{ fontSize: 13, color: 'var(--navy-500)' }}>Aucune action pour l'instant.</p>}
                  {detail.actions.map((a, i) => (
                    <div key={i} style={{ display: 'flex', gap: 10, fontSize: 13 }}>
                      <span style={{ color: 'var(--navy-500)', whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums' }}>{fmtWhen(a.timestamp)}</span>
                      <span style={{ color: 'var(--navy-900)' }}>{a.details}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>

          </div>
        </div>
      </div>

      {/* ── Barre d'action collée en bas de l'écran ─────────────────── */}
      {(() => {
        const total = detail.verified_total;
        const done = detail.verified_count;
        const missing = total - done;
        const plural = (n: number) => (n > 1 ? 's' : '');
        const blocker = validated || detail.rejected ? ''
          : missing > 0 ? `${missing} champ${plural(missing)} reste${missing > 1 ? 'nt' : ''} à vérifier`
          : detail.to_confirm > 0 ? `${detail.to_confirm} champ${plural(detail.to_confirm)} à confirmer`
          : !detail.nir_complete ? 'NIR à saisir (15 chiffres)'
          : detail.blocked_by_control ? 'Contrôle bloquant à résoudre'
          : '';
        return (
          <div className="review-actionbar">
            {actionError && <p style={{ fontSize: 13, color: 'var(--st-bloquant-fg)', marginBottom: 10, fontWeight: 600 }}>{actionError}</p>}
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 20, flexWrap: 'wrap' }}>
              <button type="button" className="btn-red-outline" onClick={() => setRejectOpen(true)} disabled={locked}>
                Rejeter
              </button>

              <div style={{ flex: 1, minWidth: 240, maxWidth: 460 }}>
                <p style={{ fontSize: 14, fontWeight: 700, color: total === 0 ? 'var(--st-valide-fg)' : 'var(--navy-900)', marginBottom: 6, fontVariantNumeric: 'tabular-nums' }}>
                  {total === 0
                    ? 'Lecture fiable, aucun champ à vérifier'
                    : `${missing} champ${plural(missing)} à vérifier sur ${total}`}
                </p>
                <div style={{ height: 6, background: 'var(--navy-100)', borderRadius: 999, overflow: 'hidden' }}>
                  <div style={{ height: '100%', width: `${total ? (done / total) * 100 : 100}%`, background: done === total ? 'var(--st-valide-fg)' : 'var(--violet-600)', borderRadius: 999, transition: 'width 250ms var(--ease)' }} />
                </div>
                <p style={{ fontSize: 12, color: 'var(--navy-500)', marginTop: 6 }}>
                  Tab champ suivant · Entrée valider · Échap retour à la file
                </p>
              </div>

              <div style={{ textAlign: 'right' }}>
                <button
                  type="button"
                  className={`btn-gradient${detail.can_validate && !busy ? '' : ' is-disabled'}`}
                  disabled={!detail.can_validate || busy}
                  onClick={validate}
                >
                  {validated ? 'Cerfa validé' : 'Valider le cerfa'}
                </button>
                {blocker && <p style={{ fontSize: 12, color: 'var(--navy-500)', marginTop: 6 }}>{blocker}</p>}
              </div>
            </div>
          </div>
        );
      })()}

      {/* ── Modale de rejet ────────────────────────────────────────── */}
      {rejectOpen && (
        <div className="modal-backdrop" onMouseDown={e => { if (e.target === e.currentTarget) setRejectOpen(false); }}>
          <div className="modal-card" style={{ maxWidth: 480 }} role="dialog" aria-modal="true" aria-label="Rejeter l'arrêt">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
              <h3 style={{ margin: 0 }}>Rejeter l'arrêt</h3>
              <button type="button" className="app-round-btn" style={{ background: 'var(--navy-100)', color: 'var(--navy-900)' }} onClick={() => setRejectOpen(false)} aria-label="Fermer">
                <IconX size={20} stroke={1.5} />
              </button>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginBottom: 16 }}>
              {REJECT_REASONS.map(r => (
                <label
                  key={r}
                  style={{
                    display: 'flex', alignItems: 'center', gap: 10, width: '100%', height: 48, padding: '0 14px', cursor: 'pointer',
                    borderRadius: 12, fontSize: 15, fontWeight: 600, color: 'var(--navy-900)',
                    border: `1.5px solid ${rejectReason === r ? 'var(--violet-600)' : 'var(--navy-200)'}`,
                    background: rejectReason === r ? 'var(--violet-50)' : '#fff',
                  }}
                >
                  <input type="radio" name="reject-reason" checked={rejectReason === r} onChange={() => setRejectReason(r)} style={{ accentColor: 'var(--violet-600)' }} />
                  {r}
                </label>
              ))}
            </div>
            <p style={{ fontSize: 14, color: 'var(--navy-500)', marginBottom: 20 }}>
              Le salarié reçoit une demande de nouveau justificatif. Le scan reste dans l'historique.
            </p>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
              <button type="button" className="btn-secondary" onClick={() => setRejectOpen(false)}>Annuler</button>
              <button type="button" className="btn-danger" onClick={confirmReject} disabled={busy}>
                {busy ? 'Rejet…' : "Rejeter l'arrêt"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
