/**
 * The claim ledger beside a chat card.
 *
 * Two surfaces, both small on purpose:
 *
 * - `ClaimChip` sits beside one stat or caveat and names the verdict for that
 *   field. It is a button because the reader who wants the evidence is the
 *   reader who will click it.
 * - `ClaimLedgerDrawer` is the lab report: claim, verdict, artefact, span, and
 *   the receipt's own hash. No score, no colour-coded dashboard -- the point is
 *   that a reader can trace a sentence to the thing that supports it.
 *
 * The distinction the drawer exists to keep visible: `computed` is the run's own
 * arithmetic, `cited` is a record in a committed document, `derived` is a stated
 * rule. A cited claim must never be shown as computed.
 */
import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import { useState } from 'react'

import {
  verifyClaimReceipt,
  type ClaimReceipt,
  type LedgerClaim,
} from '@/api/chatApi'

const TONE: Record<LedgerClaim['verdict'], string> = {
  computed: '#5cff9d',
  derived: '#8fd6ff',
  cited: '#ffd54f',
  unsupported: '#ff9d2e',
  contradicted: '#ff6b6b',
}

export function ClaimChip({ claim, onClick }: { claim: LedgerClaim; onClick?: () => void }) {
  return (
    <Box
      component="button"
      type="button"
      onClick={onClick}
      aria-label={`Claim ${claim.id} in ${claim.field}: ${claim.verdict}`}
      sx={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: 0.5,
        p: 0,
        ml: 0.5,
        border: 0,
        bgcolor: 'transparent',
        cursor: 'pointer',
        verticalAlign: 'baseline',
      }}
    >
      <Box component="span" sx={{ width: 4, height: 4, borderRadius: '50%', bgcolor: TONE[claim.verdict] }} />
      <Typography
        component="span"
        className="hud-mono"
        sx={{ fontSize: 8.5, letterSpacing: 0.4, color: TONE[claim.verdict], opacity: 0.9, '&:hover': { opacity: 1 } }}
      >
        {claim.verdict.toUpperCase()}
      </Typography>
    </Box>
  )
}

function ClaimRow({ claim, focused }: { claim: LedgerClaim; focused: boolean }) {
  return (
    <Box
      sx={{
        py: 1,
        borderTop: '1px solid',
        borderColor: 'divider',
        bgcolor: focused ? 'rgba(255,255,255,0.04)' : 'transparent',
      }}
    >
      <Stack direction="row" spacing={0.75} alignItems="baseline" sx={{ flexWrap: 'wrap' }}>
        <Typography className="hud-mono" sx={{ fontSize: 9, color: 'text.secondary' }}>
          {claim.id}
        </Typography>
        <Typography className="hud-mono" sx={{ fontSize: 9, color: TONE[claim.verdict] }}>
          {claim.verdict}
        </Typography>
        <Typography className="hud-mono" sx={{ fontSize: 9, color: 'text.secondary' }}>
          {claim.field}
        </Typography>
      </Stack>
      <Typography sx={{ fontSize: 11, mt: 0.35, lineHeight: 1.5 }}>{claim.text}</Typography>
      <Stack direction="row" spacing={0.75} sx={{ mt: 0.35, flexWrap: 'wrap' }}>
        {claim.value && (
          <Typography className="hud-mono" sx={{ fontSize: 9.5, color: 'text.secondary' }}>
            value {claim.value}
          </Typography>
        )}
        {claim.artefact_id && (
          <Typography className="hud-mono" sx={{ fontSize: 9.5, color: 'text.secondary' }}>
            {claim.artefact_id}
          </Typography>
        )}
        {claim.span && (
          <Typography className="hud-mono" sx={{ fontSize: 9.5, color: 'text.secondary', wordBreak: 'break-all' }}>
            {claim.span}
          </Typography>
        )}
      </Stack>
    </Box>
  )
}

export function ClaimLedgerDrawer({
  receipt,
  focus,
  onClose,
}: {
  receipt: ClaimReceipt
  focus?: string | null
  onClose: () => void
}) {
  const [check, setCheck] = useState<{ ok: boolean; failures: string[] } | null>(null)
  const [busy, setBusy] = useState(false)
  const summary = Object.entries(receipt.summary)
    .map(([verdict, count]) => `${verdict} ${count}`)
    .join(' · ')

  const runCheck = async () => {
    setBusy(true)
    try {
      const result = await verifyClaimReceipt(receipt.turn_id)
      setCheck({ ok: result.ok, failures: result.failures })
    } catch (err) {
      setCheck({ ok: false, failures: [err instanceof Error ? err.message : String(err)] })
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <Box
        onClick={onClose}
        sx={{ position: 'fixed', inset: 0, bgcolor: 'rgba(0,0,0,0.45)', zIndex: 1299 }}
      />
      <Box
        role="dialog"
        aria-modal="true"
        aria-label="Claim ledger"
        sx={{
          position: 'fixed',
          top: 0,
          right: 0,
          bottom: 0,
          width: { xs: '100%', sm: 440 },
          zIndex: 1300,
          overflowY: 'auto',
          bgcolor: '#0b0f0e',
          borderLeft: '1px solid',
          borderColor: 'divider',
          px: 2,
          py: 2,
        }}
      >
        <Stack direction="row" justifyContent="space-between" alignItems="baseline">
          <Typography className="hud-label">CLAIM LEDGER</Typography>
          <Button size="small" onClick={onClose} sx={{ minWidth: 0, fontSize: 10, color: 'text.secondary' }}>
            close
          </Button>
        </Stack>

        <Typography className="hud-mono" sx={{ fontSize: 9.5, color: 'text.secondary', mt: 0.5, wordBreak: 'break-all' }}>
          {receipt.turn_id} · run {receipt.run_id ?? 'none'}
        </Typography>
        <Typography className="hud-mono" sx={{ fontSize: 9.5, color: 'text.secondary', mt: 0.25, wordBreak: 'break-all' }}>
          sha256 {receipt.receipt_sha256.slice(0, 32)}…
        </Typography>
        <Typography sx={{ fontSize: 10.5, color: 'text.secondary', mt: 1, lineHeight: 1.5 }}>
          {receipt.claims.length} claims · {summary}
        </Typography>
        <Typography sx={{ fontSize: 10, color: 'text.secondary', mt: 0.75, lineHeight: 1.5 }}>
          Screening-grade, not statutory. A receipt records what supports a sentence; it is not a determination.
        </Typography>

        <Stack direction="row" spacing={1} alignItems="center" sx={{ mt: 1.25 }}>
          <Button
            size="small"
            variant="outlined"
            disabled={busy}
            onClick={() => void runCheck()}
            sx={{ fontSize: 10, py: 0.25 }}
          >
            {busy ? 'checking…' : 're-check'}
          </Button>
          {check && (
            <Typography
              className="hud-mono"
              sx={{ fontSize: 9.5, color: check.ok ? '#5cff9d' : '#ff6b6b' }}
            >
              {check.ok ? 'all checks pass' : `${check.failures.length} mismatch(es)`}
            </Typography>
          )}
        </Stack>
        {check && !check.ok && (
          <Box sx={{ mt: 0.75 }}>
            {check.failures.map((failure) => (
              <Typography key={failure} className="hud-mono" sx={{ fontSize: 9, color: '#ff6b6b', lineHeight: 1.5 }}>
                {failure}
              </Typography>
            ))}
          </Box>
        )}

        <Box sx={{ mt: 1.5 }}>
          {receipt.claims.map((claim) => (
            <ClaimRow key={claim.id} claim={claim} focused={claim.id === focus} />
          ))}
        </Box>

        <Typography className="hud-label" sx={{ fontSize: 8.5, mt: 2 }}>
          ARTEFACTS
        </Typography>
        {receipt.artefacts.map((artefact) => (
          <Box key={artefact.id} sx={{ py: 0.6, borderTop: '1px solid', borderColor: 'divider' }}>
            <Typography className="hud-mono" sx={{ fontSize: 9.5, wordBreak: 'break-all' }}>
              {artefact.id} · {artefact.kind}
            </Typography>
            <Typography className="hud-mono" sx={{ fontSize: 9, color: 'text.secondary', wordBreak: 'break-all' }}>
              sha256 {artefact.sha256.slice(0, 24)}…{artefact.locator ? ` · ${artefact.locator}` : ''}
            </Typography>
          </Box>
        ))}
      </Box>
    </>
  )
}
