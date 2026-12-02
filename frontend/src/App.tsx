/**
 * App shell — reorganized layout (spec §1.1 `App.tsx`, item C9).
 *
 * The 3D sandbox is full-bleed and the chrome floats on it:
 *   - left, full height: the LLM chat panel
 *   - top-right: scenario sliders + Run, and below it the project catalog
 *   - bottom-right: the compact stats panel
 *   - bottom-centre: view-control buttons (rotate / zoom / reset)
 *   - top-left: small brand block
 *
 * The camera has to know how much canvas the chat panel covers on the left, so
 * the study area is framed in the middle of what is actually visible. See
 * `setPanelInsetLeft`.
 */
import { useEffect, useState } from 'react'
import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import Fab from '@mui/material/Fab'
import Stack from '@mui/material/Stack'
import ToggleButton from '@mui/material/ToggleButton'
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup'
import Typography from '@mui/material/Typography'

import AppErrorBoundary from './components/AppErrorBoundary'
import ChatPanel from './components/ChatPanel'
import ComparisonPanel from './components/ComparisonPanel'
import InterventionLegend from './components/InterventionLegend'
import LoadingScreen from './components/LoadingScreen'
import ProjectCatalog from './components/ProjectCatalog'
import SceneNotice from './components/SceneNotice'
import SlidersPanel from './components/SlidersPanel'
import StatsPanel from './components/StatsPanel'
import StormPlayback from './components/StormPlayback'
import WeatherGauge from './components/WeatherGauge'
import GovernmentFitPanel from './components/GovernmentFitPanel'
import ParameterCardPanel from './components/ParameterCardPanel'
import InterventionsPanel from './components/InterventionsPanel'
import ViewButtons from './components/ViewButtons'
import UndersidePanel, { UndersideSwitch } from './components/UndersidePanel'
import WindCompass from './components/WindCompass'
import { usePlanStore } from './state/planStore'
import { useSceneStore } from './state/sceneStore'
import SandboxViewer, { setPanelInsetLeft } from './view/SandboxViewer'

const CHAT_WIDTH = 340

/**
 * What each picture actually draws, in the reviewer's own words.
 *
 * These captions are the whole of Step 1 of the funding memo: a reviewer
 * screenshots the Flood and Heat controls and reads, in the visible label,
 * which quantity is drawn -- without opening the code. The flood grid is the
 * CN-weighted runoff ACCUMULATION routed down the D8 cascade (the wetgrid
 * sidecar's `flow.field` is `cnWeightedRunoffAccumulation`), so the label says
 * flow accumulation and explicitly rules out standing depth and retained
 * storage, the two quantities it is most often mistaken for.
 *
 * The heat picture is the observed-LST-anchored field rendered as a DEPARTURE
 * FROM A LANDSAT MEAN (a site-mean anomaly, in degrees) -- not air temperature
 * and not an absolute surface temperature. Scene LC08_L2SP_122044_20220903_02_T1
 * is the canonical anchor. A solved surface-temperature field exists as a
 * separate control (Skin); it does not replace this picture, so the Landsat-mean
 * departure is the current basis for the Heat control.
 */
const FLOOD_CAPTION =
  'Flow accumulation: each cell’s total upstream runoff (m³) routed downhill. ' +
  'Not standing depth, not retained storage.'
const HEAT_CAPTION =
  'Departure from a Landsat mean (site-mean anomaly, °C). Scene ' +
  'LC08_L2SP_122044_20220903_02_T1. Not air temperature, not absolute surface ' +
  'temperature. This Landsat-mean departure is the current basis.'

function LayerToggles() {
  const layers = useSceneStore((s) => s.layers)
  const toggleLayer = useSceneStore((s) => s.toggleLayer)
  const setLayers = useSceneStore((s) => s.setLayers)
  const terrain = useSceneStore((s) => s.terrain)
  const hasWet = Boolean(terrain?.wetGridUrl)
  const hasHeat = Boolean(terrain?.heatmapUrl)
  const hasSkin = Boolean(terrain?.skinUrl)
  const skinLoading = useSceneStore((s) => s.skinLoading)
  const hasWind = Boolean(useSceneStore((s) => s.windCorridor ?? s.windDiagnosticUrl ?? s.runResult?.windLayers))
  return (
    <Stack spacing={0.75} sx={{ alignItems: 'stretch', width: 232 }}>
      {/* Flood + Heat each carry the honest caption so the toggle and its
          meaning are read together -- a bare "Flood" button is the ambiguity
          the memo steps over. */}
      <Button
        size="small"
        variant={layers.wetGrid ? 'contained' : 'outlined'}
        disabled={!hasWet}
        onClick={() => toggleLayer('wetGrid')}
        sx={{ minWidth: 0, px: 1, py: 0.4, fontSize: 10, lineHeight: 1 }}
      >
        Flood
      </Button>
      <Typography
        variant="caption"
        sx={{ fontSize: 8.5, lineHeight: 1.25, color: 'text.secondary', mt: -0.4 }}
      >
        {FLOOD_CAPTION}
      </Typography>
      <Button
        size="small"
        variant={layers.heatmap ? 'contained' : 'outlined'}
        disabled={!hasHeat}
        onClick={() => toggleLayer('heatmap')}
        sx={{ minWidth: 0, px: 1, py: 0.4, fontSize: 10, lineHeight: 1 }}
      >
        Heat
      </Button>
      <Typography
        variant="caption"
        sx={{ fontSize: 8.5, lineHeight: 1.25, color: 'text.secondary', mt: -0.4 }}
      >
        {HEAT_CAPTION}
      </Typography>
      <Button
        size="small"
        variant={layers.solvedSkin ? 'contained' : 'outlined'}
        disabled={!hasSkin && !skinLoading}
        onClick={() => toggleLayer('solvedSkin')}
        sx={{ minWidth: 0, px: 1, py: 0.4, fontSize: 10, lineHeight: 1 }}
      >
        {skinLoading ? 'Skin…' : 'Skin'}
      </Button>
      <Button
        size="small"
        variant={layers.wind ? 'contained' : 'outlined'}
        disabled={!hasWind}
        onClick={() => {
          const next = !layers.wind
          toggleLayer('wind')
          if (next) setLayers({ massing25d: true })
        }}
        sx={{ minWidth: 0, px: 1, py: 0.4, fontSize: 10, lineHeight: 1 }}
      >
        Wind
      </Button>
      <ToggleButtonGroup
        size="small"
        exclusive
        value={layers.massing25d ? '2.5d' : '3d'}
        onChange={(_, next) => {
          if (next) setLayers({ massing25d: next === '2.5d' })
        }}
        aria-label="Building style"
        sx={{
          '& .MuiToggleButton-root': {
            px: 1, py: 0.4, fontSize: 10, lineHeight: 1, minWidth: 0,
            textTransform: 'none',
          },
        }}
      >
        <ToggleButton value="3d" aria-label="Textured 3D buildings">3D</ToggleButton>
        <ToggleButton value="2.5d" aria-label="2.5D massing">2.5D</ToggleButton>
      </ToggleButtonGroup>
    </Stack>
  )
}

export default function App() {
  const sceneId = import.meta.env.VITE_SCENE_ID ?? ''
  const loadScene = useSceneStore((s) => s.load)
  const loadPlans = usePlanStore((s) => s.load)
  const scene = useSceneStore((s) => s.scene)

  const [chatOpen, setChatOpen] = useState(true)

  useEffect(() => {
    if (!sceneId) return
    void loadScene(sceneId)
    void loadPlans(sceneId)
  }, [sceneId, loadScene, loadPlans])

  // The camera framing has to know how much canvas the chat panel covers, or it
  // centres the study area in the full width and hides a third of it behind the panel.
  useEffect(() => {
    setPanelInsetLeft(chatOpen ? CHAT_WIDTH : 0)
  }, [chatOpen])

  const coords = scene
    ? `${scene.center.coordinates[1].toFixed(4)}N ${scene.center.coordinates[0].toFixed(4)}E`
    : '—'

  return (
    <AppErrorBoundary>
      <Box sx={{ position: 'relative', width: '100%', height: '100%' }}>
        <SandboxViewer />

        {/* Names the missing artefact when the sandbox cannot draw:
            no terrain, no scene id, or a failed load. Without it the failure
            mode is a blank canvas with working chrome, which reads as broken. */}
        <SceneNotice />

        <LoadingScreen />

        {chatOpen && <ChatPanel />}

        {/* Right column: scenario inputs, project catalog, stats. The whole
            column scrolls as ONE unit (not the catalog alone) so the catalog's
            project toggles are never clipped by a sibling panel or a fixed
            bottom anchor. pointer-events:auto on the scroll surface lets the
            column scroll; HudPanel opts each panel back in, and the thin
            scrollbar + panel padding keep canvas drags reachable outside it. */}
        <Box sx={{
          position: 'absolute', top: 12, right: 12, bottom: 16, zIndex: 1200,
          display: 'flex', flexDirection: 'column', gap: 1.25, width: 330,
          pointerEvents: 'none',
        }}>
          {/* Wet/Heat toggles sit to the LEFT of the scenario inputs, aligned
              to the top of that panel, not stacked on top of it. */}
          <Box sx={{
            position: 'absolute', top: 0, right: '100%', mr: 0.75,
            display: 'flex', alignItems: 'flex-start', pointerEvents: 'auto',
          }}>
            <LayerToggles />
          </Box>
          <Box sx={{
            display: 'flex', flexDirection: 'column', gap: 1.25,
            overflowY: 'auto', minHeight: 0, pointerEvents: 'auto',
            pr: 0.5, mr: -0.5,
          }}>
            <SlidersPanel />
            <ProjectCatalog />
            {/* The product: two schemes side by side on separate axes. It sits
                above the sandbox rows because the comparison is what the run
                moves, not a report on it. */}
            <ComparisonPanel />
            {/* Four rules the comparison is aiming at. The rows are the closed
                state. Cap. 499 facts stay behind Show. The parameter card
                stays collapsed beneath this panel, above the storm. */}
            <GovernmentFitPanel />
            {/* The brief's section 2 table. Collapsed by default: a reference
                table, not a status display, and it answers "what should I
                distrust about this result" rather than "what is happening". */}
            <ParameterCardPanel />
            <WeatherGauge />
            <StormPlayback />
            {/* What the user has placed on the sandbox. The run scores it with
                the toggled projects; deleting a row unpins it. */}
            <InterventionsPanel />
            <StatsPanel />
          </Box>
        </Box>

        {/* Bottom-centre: view buttons */}
        <ViewButtons />

        {/* Bottom-left: intervention legend, hidden until a plan has features.
            When the chat panel is open it shifts right of it, so it never covers
            the chat input box at the panel's bottom. */}
        <UndersidePanel offsetLeft={chatOpen ? CHAT_WIDTH + 12 : 12} />
        <InterventionLegend offsetLeft={chatOpen ? CHAT_WIDTH + 12 : 12} />
        <WindCompass offsetLeft={chatOpen ? CHAT_WIDTH + 16 : 16} />

        {/* Top-left: brand block + chat toggle */}
        <Box sx={{ position: 'absolute', top: 12, left: chatOpen ? CHAT_WIDTH + 12 : 12, zIndex: 1300, transition: 'left 0.2s' }}>
          <Stack direction="row" spacing={1.25} alignItems="center">
            <Fab
              size="small"
              aria-label={chatOpen ? 'Hide the chat panel' : 'Show the chat panel'}
              aria-expanded={chatOpen}
              onClick={() => setChatOpen((o) => !o)}
            >
              {chatOpen ? '\u2715' : '\u2630'}
            </Fab>
            <Stack
              direction="row"
              spacing={1}
              alignItems="center"
              sx={{
                px: 1.25,
                py: 0.75,
                border: '1px solid',
                borderColor: 'divider',
                backgroundColor: 'rgba(8, 13, 12, 0.86)',
                backdropFilter: 'blur(12px)',
                borderRadius: '10px',
              }}
            >
              <Box component="span" className="hud-dot" sx={{ color: '#5cff9d' }} />
              <Box>
                <Typography className="hud-label" sx={{ fontSize: 9, lineHeight: 1.3 }}>
                  {scene?.name ?? 'HSK / HT SANDBOX'}
                </Typography>
                <Typography className="hud-mono" sx={{ fontSize: 9, color: 'text.secondary', lineHeight: 1.3 }}>
                  {coords}
                </Typography>
              </Box>
            </Stack>
            <UndersideSwitch />
          </Stack>
        </Box>
      </Box>
    </AppErrorBoundary>
  )
}
