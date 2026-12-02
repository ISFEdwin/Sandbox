/**
 * The ground switch, and the reading that appears when the ground is off.
 *
 * The viewer draws the volumes. This panel says what they are allowed to mean:
 * a tank's store is footprint times stated depth, drainage is drawn and not
 * scored, and nothing here is a run.
 */
import { useEffect, useState } from 'react'
import Box from '@mui/material/Box'
import Typography from '@mui/material/Typography'

import { listInterventions } from '@/api/planApi'
import { usePlanStore } from '@/state/planStore'
import { useSandboxStore } from '@/state/sandboxStore'
import { useSceneStore } from '@/state/sceneStore'
import {
  CUTAWAY_DEPTH_SCALE,
  CUTAWAY_DROP_M,
  cutawayFeatureFrom,
  formatArea,
  formatMetres,
  mergeCutaway,
  useCutawayStore,
  type CutawayItem,
} from '@/undersideReading'

function useCutawayFeed(open: boolean) {
  const selected = usePlanStore((s) => s.selectedPlanIds)
  const sandbox = useSandboxStore((s) => s.features)
  const setFeatures = useCutawayStore((s) => s.setFeatures)
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    if (!open) return
    let cancelled = false
    setLoading(true)
    void (async () => {
      const plans = await Promise.all(
        selected.map((id) =>
          listInterventions(id).catch(() => ({ type: 'FeatureCollection' as const, features: [] })),
        ),
      )
      if (cancelled) return
      const fromPlans = plans.flatMap((collection) =>
        collection.features
          .map((feature) => cutawayFeatureFrom(feature))
          .filter((item): item is CutawayItem => item !== null),
      )
      const fromSandbox = sandbox
        .map((feature) => cutawayFeatureFrom(feature))
        .filter((item): item is CutawayItem => item !== null)
      // Sandbox rows are the ones the user pinned, so they win a shared id.
      setFeatures(mergeCutaway([fromPlans, fromSandbox]))
      setLoading(false)
    })()
    return () => {
      cancelled = true
    }
  }, [open, selected, sandbox, setFeatures])

  return loading
}

export function UndersideSwitch() {
  const aboveGround = useSceneStore((s) => s.aboveGround)
  const setAboveGround = useSceneStore((s) => s.setAboveGround)
  const open = !aboveGround
  return (
    <Box
      component="button"
      type="button"
      role="switch"
      aria-checked={aboveGround}
      aria-label={aboveGround ? 'Above ground on' : 'Above ground off'}
      onClick={() => setAboveGround(!aboveGround)}
      sx={{
        display: 'flex',
        alignItems: 'center',
        gap: 1,
        px: 1.25,
        py: 0.75,
        border: '1px solid',
        borderColor: 'divider',
        borderRadius: '999px',
        backgroundColor: 'rgba(8, 13, 12, 0.9)',
        color: 'text.primary',
        cursor: 'pointer',
        font: 'inherit',
      }}
    >
      <Typography className="hud-label" sx={{ fontSize: 9, letterSpacing: '0.12em' }}>
        Above ground
      </Typography>
      <Box
        aria-hidden
        sx={{
          width: 36,
          height: 20,
          borderRadius: '999px',
          position: 'relative',
          backgroundColor: open ? '#0d2c33' : '#163528',
          boxShadow: open
            ? 'inset 0 0 0 1px rgba(63, 224, 255, 0.45)'
            : 'inset 0 0 0 1px rgba(92, 255, 157, 0.35)',
        }}
      >
        <Box
          sx={{
            position: 'absolute',
            top: 2,
            left: 2,
            width: 16,
            height: 16,
            borderRadius: '50%',
            backgroundColor: open ? '#3fe0ff' : '#5cff9d',
            transform: open ? 'translateX(16px)' : 'none',
            transition: 'transform 0.2s ease',
          }}
        />
      </Box>
      <Typography className="hud-mono" sx={{ fontSize: 10, color: open ? '#3fe0ff' : '#5cff9d', minWidth: 18 }}>
        {aboveGround ? 'On' : 'Off'}
      </Typography>
    </Box>
  )
}

function Card({ item }: { item: CutawayItem }) {
  const colour = item.kind === 'drainage' || item.kind === 'drainage_alignment' ? '#e3b341' : '#1f6feb'
  return (
    <Box sx={{ border: '1px solid', borderColor: 'divider', borderRadius: '10px', p: 1, mb: 0.75 }}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75 }}>
        <Box sx={{ width: 8, height: 8, borderRadius: '2px', backgroundColor: colour, flex: 'none' }} />
        <Typography sx={{ fontSize: 13, fontWeight: 600 }}>{item.label}</Typography>
      </Box>
      {item.areaM2 > 0 && (
        <Row k="Footprint" v={formatArea(item.areaM2)} />
      )}
      {item.depthM !== null && <Row k="Stated depth" v={`${item.depthM.toFixed(1)} m`} />}
      {item.storeM3 !== null && <Row k="Store, footprint × depth" v={formatMetres(item.storeM3, 'm³')} />}
      {item.depthRefused && (
        <Typography sx={{ mt: 0.5, fontSize: 12, color: 'text.secondary' }}>{item.depthRefused}</Typography>
      )}
      {item.scored && (
        <Typography sx={{ mt: 0.5, fontSize: 12.5, lineHeight: 1.4, color: '#c5d4cc' }}>
          A run adds this depth on these cells to storage capacity. This view does not run the storm.
        </Typography>
      )}
      {!item.scored && item.buried && (
        <Typography sx={{ mt: 0.5, fontSize: 12.5, lineHeight: 1.4, color: '#c5d4cc' }}>
          Drawn. The model has no pipe or outfall capacity, so no volume is claimed.
        </Typography>
      )}
      {item.basis && (
        <Typography sx={{ mt: 0.5, fontSize: 11, lineHeight: 1.35, color: 'text.secondary' }}>{item.basis}</Typography>
      )}
    </Box>
  )
}

function Row({ k, v }: { k: string; v: string }) {
  return (
    <Box sx={{ display: 'flex', justifyContent: 'space-between', gap: 1, mt: 0.4 }}>
      <Typography className="hud-mono" sx={{ fontSize: 10, color: 'text.secondary' }}>{k}</Typography>
      <Typography className="hud-mono" sx={{ fontSize: 10 }}>{v}</Typography>
    </Box>
  )
}

export default function UndersidePanel({ offsetLeft }: { offsetLeft: number }) {
  const aboveGround = useSceneStore((s) => s.aboveGround)
  const open = !aboveGround
  const loading = useCutawayFeed(open)
  const features = useCutawayStore((s) => s.features)
  if (!open) return null

  const buried = features.filter((item) => item.buried)
  const tanks = buried.filter((item) => item.storeM3 !== null)
  const store = tanks.reduce((sum, item) => sum + (item.storeM3 ?? 0), 0)

  return (
    <Box
      sx={{
        position: 'absolute',
        top: 64,
        left: offsetLeft,
        zIndex: 1250,
        width: 320,
        maxHeight: 'calc(100% - 96px)',
        overflow: 'auto',
        p: 1.5,
        border: '1px solid',
        borderColor: 'divider',
        borderRadius: '10px',
        backgroundColor: 'rgba(10, 16, 14, 0.92)',
        backdropFilter: 'blur(12px)',
        pointerEvents: 'auto',
      }}
    >
      <Typography className="hud-label" sx={{ fontSize: 9, mb: 0.5 }}>
        Under the ground
      </Typography>
      <Typography sx={{ fontSize: 16, fontWeight: 600, letterSpacing: '-0.02em', mb: 0.5 }}>
        What was added underneath
      </Typography>
      {loading && buried.length === 0 ? (
        <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>Reading the plans that are on.</Typography>
      ) : buried.length === 0 ? (
        <Typography sx={{ fontSize: 13, lineHeight: 1.45, color: 'text.secondary' }}>
          Nothing buried is on the sandbox. Turn on a project that carries an underground tank, or place one.
          The outlines are the surface that was switched off.
        </Typography>
      ) : (
        <>
          <Typography sx={{ fontSize: 13, lineHeight: 1.45, color: 'text.secondary', mb: 1 }}>
            {tanks.length > 0
              ? `${formatMetres(store, 'm³')} of stated store from what is on. Each tank stays in m³.`
              : 'The buried lines are drawn. None of them is a store.'}
          </Typography>
          {tanks.length > 0 && (
            <Typography sx={{ fontSize: 12.5, lineHeight: 1.4, mb: 1 }}>
              The ledger classes a tank cell as retention, not as green-and-water.
            </Typography>
          )}
          {buried.map((item) => (
            <Card key={item.id} item={item} />
          ))}
        </>
      )}
      <Typography className="hud-mono" sx={{ mt: 1, fontSize: 10, lineHeight: 1.45, color: 'text.secondary' }}>
        Broad-brush cutaway. Not a statutory determination and not a drainage impact assessment.
        Heights below ground are drawn ×{CUTAWAY_DEPTH_SCALE} and lowered {CUTAWAY_DROP_M} m clear of the plan.
        The metres on each card are the stated depths. No combined score. The camera stays above the ground.
      </Typography>
    </Box>
  )
}
