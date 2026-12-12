import React from 'react'
import {AbsoluteFill, Composition, Easing, interpolate, registerRoot, useCurrentFrame, useVideoConfig} from 'remotion'

const sample = {brand: '样例制衣', order: 'PK-024', field: '件数', value: '168', unit: '件', row: 'A-03'}
const steps = ['定位原单', '提取字段', '人工核对', '写入箱单']
const green = '#076453'
const amber = '#ffd46f'

function FieldTrace({brand, order, field, value, unit, row}) {
  const frame = useCurrentFrame()
  const {width, height, fps} = useVideoConfig()
  const vertical = height > width
  const phase = Math.min(3, Math.floor(frame / (fps * 3)))
  const ramp = start => interpolate(frame / fps, [start, start + 0.8], [0, 1], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.inOut(Easing.cubic),
  })
  const travel = ramp(3)
  const gap = vertical ? 200 : 160
  const cardWidth = vertical ? 880 : 760
  const cardHeight = 420
  const span = vertical ? cardHeight + gap : cardWidth + gap
  const position = progress => ({
    position: 'absolute',
    left: width / 2 - cardWidth / 2 + (vertical ? 0 : span * (progress - 0.5)),
    top: height / 2 - cardHeight / 2 + (vertical ? span * (progress - 0.5) : 0),
  })
  const cell = {width: 230, height: 92, borderRadius: 18, display: 'grid', placeItems: 'center', fontSize: 49, fontWeight: 700}
  return <AbsoluteFill style={{background: '#f3f2ed', fontFamily: 'PingFang SC, sans-serif', color: '#16352e'}}>
    <div style={{position: 'absolute', left: 100, top: 66, right: 100, display: 'flex', justifyContent: 'space-between', fontSize: 30, color: green}}>
      <b>{brand}　/　{order}</b><span>模拟数据　·　0{phase + 1} / 04</span>
    </div>
    <div style={{textAlign: 'center', marginTop: vertical ? 200 : 137, fontSize: 76, fontWeight: 700}}>
      {['先找到原单上的' + field, '把数字带到对应行', '对照原单，确认无误', '已写入 ' + row + ' 行'][phase]}
    </div>
    {[0, 1].map(target => <div key={target} style={{...position(target), width: cardWidth, height: cardHeight, background: 'white', borderRadius: 32, boxShadow: '0 26px 70px #15352e13', opacity: target ? 0.4 + 0.6 * ramp(2) : 1 - 0.4 * ramp(9)}}>
      <div style={{margin: 48, fontSize: 43, fontWeight: 650}}>{target ? '装箱明细表' : '原始装箱记录'}</div>
      <div style={{margin: '0 48px', display: 'flex', justifyContent: 'space-between', paddingBottom: 22, borderBottom: '2px solid #dae1dc', fontSize: 30, color: '#637770'}}>
        <span>箱号</span><span style={{width: 230, textAlign: 'center'}}>{field} / {unit}</span>
      </div>
      <div style={{position: 'absolute', left: 48, top: 244, fontSize: 48}}>{row}</div>
      <div style={{...cell, position: 'absolute', top: 230, right: 48, background: target ? '#e8eee9' : amber}}>{target ? '—' : value}</div>
      <div style={{position: 'absolute', bottom: 32, left: 48, fontSize: 28, color: green}}>
        {target ? ['等待提取', '待核对', '人工确认 ✓', '已写入 ✓'][phase] : '保留原始记录'}
      </div>
    </div>)}
    <div style={{...position(travel), width: cardWidth, pointerEvents: 'none'}}>
      <div style={{...cell, position: 'absolute', top: 230, right: 48, background: phase >= 2 ? green : amber, color: phase >= 2 ? 'white' : '#16352e', transform: `scale(${1 + 0.13 * (ramp(0.5) - ramp(2.1) + ramp(6) - ramp(7.3))})`}}>{value}</div>
    </div>
    <div style={{position: 'absolute', left: 100, right: 100, bottom: vertical ? 175 : 106, display: 'flex', gap: 16}}>
      {steps.map((label, index) => <div key={label} style={{flex: 1, paddingTop: 24, fontSize: 32, borderTop: `8px solid ${index <= phase ? green : '#ccd6d0'}`, color: index <= phase ? green : '#64736f'}}>{label}</div>)}
    </div>
  </AbsoluteFill>
}

function Root() {
  return <>{['Wide', 'Tall'].map(layout => <Composition key={layout} id={layout} component={FieldTrace}
    width={layout === 'Wide' ? 1920 : 1080} height={layout === 'Wide' ? 1080 : 1920}
    durationInFrames={360} fps={30} defaultProps={sample} />)}</>
}

registerRoot(Root)
