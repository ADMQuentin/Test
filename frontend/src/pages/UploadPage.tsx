import { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useI18n } from '../lib/i18n';
import {
  IconFolderUp,
  IconFiles,
  IconLoader2,
  IconCircleCheck,
  IconAlertCircle,
  IconClock,
  IconGauge,
  IconAlertTriangle,
  IconBan,
} from '@tabler/icons-react';

// ── Types ──────────────────────────────────────────────────────────────────

type FileStatus = {
  id: string | null;
  filename: string;
  status: 'pending' | 'uploading' | 'processing' | 'done' | 'error' | 'ignored';
  current_step: string;
  error_message?: string;
  doc_status?: string;
};

// ── Step icon helper ────────────────────────────────────────────────────────

function StepIcon({ status }: { status: FileStatus['status'] }) {
  const style = { flexShrink: 0 as const };
  switch (status) {
    case 'pending':
      return <IconClock size={18} stroke={1.5} style={{ ...style, color: 'var(--hrp-gris)' }} />;
    case 'uploading':
      return <IconLoader2 size={18} stroke={1.5} style={{ ...style, color: 'var(--hrp-violet)', animation: 'spin 0.7s linear infinite' }} />;
    case 'processing':
      return <IconLoader2 size={18} stroke={1.5} style={{ ...style, color: 'var(--hrp-violet)', animation: 'spin 0.7s linear infinite' }} />;
    case 'done':
      return <IconCircleCheck size={18} stroke={1.5} style={{ ...style, color: 'var(--hrp-violet)' }} />;
    case 'error':
      return <IconAlertCircle size={18} stroke={1.5} style={{ ...style, color: 'var(--hrp-orange)' }} />;
    case 'ignored':
      return <IconAlertCircle size={18} stroke={1.5} style={{ ...style, color: 'var(--hrp-gris)' }} />;
    default:
      return <IconClock size={18} stroke={1.5} style={{ ...style, color: 'var(--hrp-gris)' }} />;
  }
}

// ── Step text colour ────────────────────────────────────────────────────────

const STEP_COLOR: Record<string, string> = {
  pending:    'var(--hrp-gris)',
  uploading:  'var(--hrp-violet)',
  processing: 'var(--hrp-violet)',
  done:       'var(--hrp-violet)',
  error:      'var(--hrp-orange)',
  ignored:    'var(--hrp-gris)',
};

// ── Status pill badge ───────────────────────────────────────────────────────

function StatusBadge({ s }: { s: string | undefined }) {
  const { t } = useI18n();
  if (!s) return null;
  if (s === 'valide') {
    return (
      <span className="status-valide">
        <IconCircleCheck size={12} stroke={1.5} style={{ color: 'var(--status-ok-icon)' }} />
        {t('dq.s.valid')}
      </span>
    );
  }
  if (s === 'a_verifier') {
    return (
      <span className="status-a-verifier">
        <IconAlertTriangle size={12} stroke={1.5} style={{ color: 'var(--status-warn-icon)' }} />
        {t('dq.s.check')}
      </span>
    );
  }
  if (s === 'bloquant') {
    return (
      <span className="status-bloquant">
        <IconBan size={12} stroke={1.5} style={{ color: 'var(--status-err-icon)' }} />
        {t('dq.s.blocking')}
      </span>
    );
  }
  return null;
}

// ── Upload page ─────────────────────────────────────────────────────────────

export default function UploadPage({ embedded = false }: { embedded?: boolean }) {
  const { t } = useI18n();
  const navigate = useNavigate();
  // Steps are stored with their French wording (some come from the server); they are translated when displayed.
  const STEP_KEY: Record<string, string> = { 'Format non supporté': 'up.unsupported', 'Envoi en cours…': 'up.sending', 'En attente': 'im.step.waiting', "Erreur d'envoi": 'up.sendErr' };
  const stepText = (step: string) => (STEP_KEY[step] ? t(STEP_KEY[step]) : /lecture|extraction/i.test(step) ? t('im.step.read') : /contrôle/i.test(step) ? t('im.step.checks') : step);
  const [files, setFiles] = useState<FileStatus[]>([]);
  const [dragging, setDragging] = useState(false);
  const [startTime, setStartTime] = useState<number | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [pagesPerMin, setPagesPerMin] = useState<number>(0);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const doneCount = files.filter(f => f.status === 'done' || f.status === 'error').length;
  const totalCount = files.filter(f => f.status !== 'ignored').length;
  const allFinished = totalCount > 0 && doneCount === totalCount;

  // ── Elapsed timer ──────────────────────────────────────────────────────
  useEffect(() => {
    if (!startTime) return;
    if (allFinished) {
      if (timerRef.current) clearInterval(timerRef.current);
      return;
    }
    timerRef.current = setInterval(() => {
      setElapsed(Math.round((Date.now() - startTime) / 1000));
    }, 1000);
    return () => { if (timerRef.current) clearInterval(timerRef.current); };
  }, [startTime, allFinished]);

  // ── Poll status ────────────────────────────────────────────────────────
  useEffect(() => {
    if (totalCount === 0) return;
    if (allFinished) {
      if (pollRef.current) clearInterval(pollRef.current);
      return;
    }
    pollRef.current = setInterval(async () => {
      try {
        const res = await fetch('/api/documents');
        if (!res.ok) return;
        const data = await res.json();
        const serverDocs: Record<string, any> = {};
        for (const d of data.documents) serverDocs[d.id] = d;

        setFiles(prev =>
          prev.map(f => {
            if (!f.id || f.status === 'done' || f.status === 'error' || f.status === 'ignored') return f;
            const srv = serverDocs[f.id];
            if (!srv) return f;
            return {
              ...f,
              status: srv.status as FileStatus['status'],
              current_step: srv.current_step || f.current_step,
              error_message: srv.error_message,
              doc_status: srv.doc_status,
            };
          })
        );

        // Update throughput
        const nowDone = Object.values(serverDocs).filter((d: any) => d.status === 'done').length;
        if (startTime && nowDone > 0) {
          const mins = (Date.now() - startTime) / 60000;
          setPagesPerMin(Math.round(nowDone / Math.max(mins, 0.01)));
        }
      } catch (_) {/* ignore */}
    }, 2000);

    return () => { if (pollRef.current) clearInterval(pollRef.current); };
  }, [totalCount, allFinished, startTime]);

  // ── Upload files to backend ────────────────────────────────────────────
  const uploadFiles = useCallback(async (fileList: File[]) => {
    if (fileList.length === 0) return;

    const ALLOWED = ['application/pdf', 'image/jpeg', 'image/png', 'image/jpg'];
    const allowed: File[] = [];
    const ignored: string[] = [];

    for (const f of fileList) {
      const ext = f.name.split('.').pop()?.toLowerCase() || '';
      if (ALLOWED.includes(f.type) || ['pdf','jpg','jpeg','png'].includes(ext)) {
        allowed.push(f);
      } else {
        ignored.push(f.name);
      }
    }

    if (!startTime) setStartTime(Date.now());

    const ignoredRows: FileStatus[] = ignored.map(name => ({
      id: null, filename: name, status: 'ignored',
      current_step: 'Format non supporté',
    }));

    const uploadRows: FileStatus[] = allowed.map(f => ({
      id: null, filename: f.name, status: 'uploading',
      current_step: 'Envoi en cours…',
    }));

    setFiles(prev => [...prev, ...ignoredRows, ...uploadRows]);

    const formData = new FormData();
    for (const f of allowed) formData.append('files', f);

    try {
      const res = await fetch('/api/documents/upload', {
        method: 'POST',
        body: formData,
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();

      const idMap: Record<string, string> = {};
      for (const doc of data.documents) idMap[doc.filename] = doc.id;

      setFiles(prev =>
        prev.map(f => {
          if (f.status !== 'uploading') return f;
          const id = idMap[f.filename];
          return id
            ? { ...f, id, status: 'processing', current_step: 'En attente' }
            : f;
        })
      );
    } catch (err) {
      setFiles(prev =>
        prev.map(f =>
          f.status === 'uploading'
            ? { ...f, status: 'error', current_step: "Erreur d'envoi", error_message: String(err) }
            : f
        )
      );
    }
  }, [startTime]);

  // ── Drag & drop handlers ───────────────────────────────────────────────
  const onDragOver = (e: React.DragEvent) => { e.preventDefault(); setDragging(true); };
  const onDragLeave = () => setDragging(false);
  const onDrop = async (e: React.DragEvent) => {
    e.preventDefault();
    setDragging(false);
    const allFiles: File[] = [];
    const items = e.dataTransfer.items;
    if (items) {
      const entries: FileSystemEntry[] = [];
      for (let i = 0; i < items.length; i++) {
        const entry = items[i].webkitGetAsEntry?.();
        if (entry) entries.push(entry);
      }
      for (const entry of entries) await collectFiles(entry, allFiles);
    } else {
      for (let i = 0; i < e.dataTransfer.files.length; i++) {
        allFiles.push(e.dataTransfer.files[i]);
      }
    }
    uploadFiles(allFiles);
  };

  const onFileInput = (e: React.ChangeEvent<HTMLInputElement>) => {
    const fileList = Array.from(e.target.files || []);
    uploadFiles(fileList);
    e.target.value = '';
  };

  const formatElapsed = (s: number) => {
    if (s < 60) return `${s}s`;
    return `${Math.floor(s / 60)}min ${s % 60}s`;
  };

  return (
    <div>

      <div style={{ maxWidth: 900, margin: '0 auto', padding: embedded ? 0 : '0 0 80px' }}>
        {/* Page title */}
        {!embedded && (
        <div style={{ marginBottom: 32 }}>
          <p className="hrp-surtitre" style={{ marginBottom: 10 }}>{t('up.step')}</p>
          <h1 style={{ fontSize: 36, marginBottom: 8 }}>
            {t('up.h1.a')}<strong>{t('up.h1.b')}</strong>
          </h1>
          <p style={{ color: 'var(--hrp-gris)' }}>
            {t('up.lead')}
          </p>
        </div>
        )}

        {/* ── Global progress bar ──────────────────────────────────────── */}
        {totalCount > 0 && (
          <div className="card-white" style={{ marginBottom: 24, padding: '16px 20px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10, flexWrap: 'wrap', gap: 8 }}>
              <span style={{ fontWeight: 700, color: 'var(--hrp-nuit)' }}>
                {t(doneCount > 1 ? 'up.progress.many' : 'up.progress.one', { done: doneCount, total: totalCount })}
              </span>
              <div style={{ display: 'flex', gap: 20, fontSize: 13, color: 'var(--hrp-gris)', alignItems: 'center' }}>
                {startTime && (
                  <span style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
                    <IconClock size={14} stroke={1.5} />
                    {formatElapsed(elapsed)}
                  </span>
                )}
                {pagesPerMin > 0 && (
                  <span style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
                    <IconGauge size={14} stroke={1.5} />
                    {t('up.ppm', { n: pagesPerMin })}
                  </span>
                )}
              </div>
            </div>
            <div style={{ height: 8, background: 'var(--hrp-lavande)', borderRadius: 999, overflow: 'hidden' }}>
              <div
                style={{
                  height: '100%',
                  width: `${totalCount > 0 ? (doneCount / totalCount) * 100 : 0}%`,
                  background: 'linear-gradient(90deg, var(--hrp-violet-fonce), var(--hrp-violet))',
                  borderRadius: 999,
                  transition: 'width 0.5s ease',
                }}
              />
            </div>
          </div>
        )}

        {/* ── Drop zone ────────────────────────────────────────────────── */}
        <div
          onDragOver={onDragOver}
          onDragLeave={onDragLeave}
          onDrop={onDrop}
          onClick={() => fileInputRef.current?.click()}
          style={{
            border: `2px dashed ${dragging ? 'var(--hrp-violet)' : 'var(--hrp-bordure)'}`,
            borderRadius: 12,
            background: dragging ? 'var(--hrp-violet-pale)' : 'var(--hrp-lavande)',
            padding: '48px 24px',
            textAlign: 'center',
            cursor: 'pointer',
            transition: 'all 0.25s cubic-bezier(0.4,0,0.2,1)',
            marginBottom: 28,
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'center', marginBottom: 16 }}>
            <IconFolderUp size={48} stroke={1.5} style={{ color: 'var(--hrp-violet)' }} />
          </div>
          <p style={{ fontWeight: 700, color: 'var(--hrp-nuit)', marginBottom: 6 }}>
            {t('up.drop')}
          </p>
          <p style={{ fontSize: 13, color: 'var(--hrp-gris)', marginBottom: 16 }}>
            {t('up.or')}
          </p>
          <button
            className="btn-secondary"
            onClick={e => { e.stopPropagation(); fileInputRef.current?.click(); }}
          >
            <IconFiles size={16} stroke={1.5} />
            {t('up.choose')}
          </button>
          <input
            ref={fileInputRef}
            type="file"
            multiple
            accept=".pdf,.jpg,.jpeg,.png"
            style={{ display: 'none' }}
            onChange={onFileInput}
          />
        </div>

        {/* ── File list ────────────────────────────────────────────────── */}
        {files.length > 0 && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginBottom: 32 }}>
            {files.map((f, i) => (
              <div
                key={i}
                className="card-white"
                style={{ padding: '12px 16px', display: 'flex', alignItems: 'center', gap: 12 }}
              >
                {/* Status icon */}
                <StepIcon status={f.status} />

                {/* Filename */}
                <span
                  style={{
                    flex: 1,
                    fontSize: 13,
                    fontWeight: 600,
                    color: 'var(--hrp-nuit)',
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                    whiteSpace: 'nowrap',
                  }}
                >
                  {f.filename}
                </span>

                {/* Step label */}
                <span
                  style={{
                    fontSize: 12,
                    color: STEP_COLOR[f.status] || 'var(--hrp-gris)',
                    fontWeight: 600,
                    flexShrink: 0,
                  }}
                >
                  {f.error_message
                    ? t('up.error', { msg: f.error_message.slice(0, 60) })
                    : stepText(f.current_step)}
                </span>

                {/* Doc status badge */}
                <StatusBadge s={f.doc_status} />
              </div>
            ))}
          </div>
        )}

        {/* ── Action buttons ───────────────────────────────────────────── */}
        <div style={{ display: 'flex', gap: 12, justifyContent: 'flex-end', flexWrap: 'wrap' }}>
          {files.length > 0 && (
            <button className="btn-secondary" onClick={() => fileInputRef.current?.click()}>
              <IconFolderUp size={16} stroke={1.5} />
              {t('up.add')}
            </button>
          )}
          {allFinished && (
            <button className="btn-primary" onClick={() => navigate('/file')}>
              {t('up.dashboard')}
            </button>
          )}
          {!allFinished && doneCount > 0 && (
            <button className="btn-secondary" onClick={() => navigate('/file')}>
              {t('up.dashboardBusy')}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

// ── Recursive folder traversal ─────────────────────────────────────────────
async function collectFiles(entry: FileSystemEntry, result: File[]): Promise<void> {
  if (entry.isFile) {
    await new Promise<void>(resolve => {
      (entry as FileSystemFileEntry).file(f => { result.push(f); resolve(); });
    });
  } else if (entry.isDirectory) {
    const reader = (entry as FileSystemDirectoryEntry).createReader();
    const entries = await new Promise<FileSystemEntry[]>(resolve => {
      reader.readEntries(resolve);
    });
    for (const child of entries) await collectFiles(child, result);
  }
}
