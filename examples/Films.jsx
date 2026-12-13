import React from 'react'
import {AbsoluteFill, Composition, registerRoot, useCurrentFrame} from 'remotion'

const sans = 'Avenir Next, PingFang SC, Noto Sans CJK SC, sans-serif'
const ease = (frame, start, end) => {
  const progress = Math.min(1, Math.max(0, (frame - start) / (end - start)))
  return progress ** 2 * (3 - 2 * progress)
}

function Sine({accent}) {
  const frame = useCurrentFrame()
  const degrees = Math.round(90 * (ease(frame, 15, 92) + ease(frame, 122, 201)))
  const radians = degrees * Math.PI / 180
  const height = Math.sin(radians)
  const offset = 294 * Math.cos(radians)
  const ink = '#112a42'
  const blue = '#255bdf'
  const caption = degrees === 90 ? '到达最高点，正弦值为 1' :
    degrees === 180 ? '回到横轴，正弦值归零' :
    degrees < 90 ? '点越高，正弦值越大' : '点往下走，正弦值变小'
  return <AbsoluteFill style={{background:'#faf7ef',fontFamily:sans,color:ink}}>
    <svg viewBox="0 0 900 1600" fontWeight="600">
      <defs>
        <pattern id="grid" width="36" height="36" patternUnits="userSpaceOnUse">
          <circle cx="2" cy="2" r="1.8" fill="#d3d5cc"/>
        </pattern>
      </defs>
      <rect x="55" y="390" width="790" height="760" rx="46" fill="url(#grid)"/>
      <text x="72" y="108" fontSize="26" letterSpacing="5" fill={blue}>几何放映室　/　01</text>
      <path d="M648 95h180" stroke={ink} strokeWidth="3"/>
      <path d="M648 95h180" stroke={accent} strokeWidth="9" pathLength="1" strokeDasharray={`${frame/239} 1`}/>
      <text x="65" y="242" fontSize="96" fontWeight="800">正弦是什么？</text>
      <text x="71" y="331" fontSize="43">单位圆上，<tspan fill={accent}>点的纵坐标</tspan>就是正弦值。</text>
      <g transform="translate(450 770)">
        <circle r="294" fill="#e5ebff" fillOpacity=".65" stroke={blue} strokeWidth="5"/>
        <path d="M-355 0h710m-12 -9 12 9-12 9M0 346v-696m-9 12 9-12 9 12" stroke={ink} strokeWidth="3" fill="none"/>
        <g fontSize="31" fill={ink}>
          <text x="-36" y="-307">1</text><text x="302" y="42">1</text>
          <text x="-60" y="337">−1</text><text x="-43" y="42">0</text>
        </g>
        <path d={`M294 0 A294 294 0 0 0 ${offset} ${-294*height}`} fill="none" stroke={blue} strokeWidth="12"/>
        <path d={`M0 0L${offset} ${-294*height}`} stroke={blue} strokeWidth="7"/>
        <path d={`M0 ${-294*height}h${offset}`} stroke={accent} strokeWidth="4" strokeDasharray="9 8"/>
        <path d={`M${offset} 0v${-294*height}`} stroke={accent} strokeWidth="12" strokeLinecap="round"/>
        <circle r="8" fill={ink}/>
        <circle cx={offset} cy={-294*height} r="20" stroke="white" strokeWidth="6" fill={accent}/>
      </g>
      <rect x="60" y="1180" width="780" height="310" rx="46" fill={ink}/>
      <g textAnchor="middle" fill="white">
        <text x="450" y="1325" fontSize="84" fontWeight="700">sin {degrees}° {degrees % 90 ? '≈' : '='} <tspan fill="#ffb08b">{height.toFixed(2)}</tspan></text>
        <text x="450" y="1421" fontSize="40">{caption}</text>
      </g>
    </svg>
  </AbsoluteFill>
}

function Dune({brand, line, cues = [], notesSize = 26}) {
  const frame = useCurrentFrame()
  const cue = (name, fallback) => cues.find(event => event.type === 'motion' && event.name === name)?.frame ?? fallback
  const tagline = cue('tagline', 35)
  const notes = cue('notes', 105)
  const travel = frame / 209
  const reveal = ease(frame, 0, 65)
  const gold = '#ffdfaa'
  return <AbsoluteFill style={{fontFamily:sans}}>
    <svg viewBox="0 0 1600 900" fill="#411f23">
      <defs>
        {Object.entries({
          sky:['#b34b36','#ffac68','#ffe2ad'],
          sand:['#d57440','#8e362a','#562428'],
          earth:['#762d24','#371b22'],
          glass:['#441d18','#d77527','#ffbd54','#c96014','#9b350d','#421719','#f99b45','#461c17'],
          lid:['#150e15','#583029','#27181c','#120c11'],
        }).map(([name, colors]) =>
          <linearGradient key={name} id={name} x2={['sky','sand','earth'].includes(name)?0:1} y2={['sky','sand','earth'].includes(name)?1:0}>
            {colors.map((color,index)=><stop key={index} offset={index/(colors.length-1)} stopColor={color}/>)}
          </linearGradient>)}
        <clipPath id="body"><rect width="352" height="428" rx="76"/></clipPath>
      </defs>
      <rect width="1600" height="900" fill="url(#sky)"/>
      <circle cx="1150" cy={245+150*travel} r="298" fill="#ffe7ae"/>
      <path transform={`translate(${-100*travel} 0)`} d="M0 650 Q400 580 800 510 T1750 285V900H0Z" fill="#e18a52"/>
      <path transform={`translate(${130*travel} 0)`} d="M-200 465Q200 506 790 672T1650 430V900H-200Z" fill="url(#sand)"/>
      <path d="M0 810Q470 655 950 683T1600 520V900H0Z" fill="url(#earth)"/>
      <g transform={`translate(${140+40*reveal} 0)`}>
        <text y="182" fontSize="24" letterSpacing="9">N° 08　 /　 PARFUM</text>
        <text x="-9" y="340" fontFamily="Didot, Times New Roman, serif" fontSize="136" letterSpacing="8">{brand}</text>
        <path d={`M0 397h${540*reveal}`} stroke="#411f23" strokeWidth="2"/>
        <text y="480" fontSize="46" letterSpacing="10" opacity={ease(frame,tagline,tagline+43)}>{line}</text>
        <text y="784" fontSize={notesSize} fill={gold} letterSpacing="8" opacity={ease(frame,notes,notes+39)}>苦橙　·　琥珀　·　雪松</text>
      </g>
      <g transform={`translate(1150 753) scale(${0.82+0.15*reveal+0.05*travel})`}>
        <ellipse cx="45" rx="285" ry="27" fill="#1f0d12" opacity=".6"/>
        <g transform="translate(-176 -428)">
          <rect x="118" y="-85" width="116" height="100" fill="url(#glass)"/>
          <rect x="68" y="-190" width="216" height="134" rx="17" fill="url(#lid)"/>
          <path d="M82 -64h188" stroke={gold} strokeWidth="3"/>
          <rect width="352" height="428" rx="76" fill="url(#glass)" stroke={gold} strokeWidth="4"/>
          <rect x="16" y="17" width="320" height="384" rx="63" fill="#8e300e" fillOpacity=".35" stroke="#ffbc62" strokeWidth="3"/>
          <rect x="43" y="98" width="266" height="216" fill="#ffe6b9"/>
          <g textAnchor="middle" x="176">
            <text x="176" y="187" fontFamily="Didot, Times New Roman, serif" fontSize="49" letterSpacing="2">{brand}</text>
            <text x="176" y="245" fontSize="17" letterSpacing="6">N° 08</text>
            <text x="176" y="282" fontSize="12" letterSpacing="3">EAU DE PARFUM</text>
          </g>
          <g clipPath="url(#body)">
            <path transform={`translate(${-160+770*ease(frame,54,158)} 0)`} d="M0 0h84L-96 428h-84Z" fill="white" opacity=".21"/>
          </g>
        </g>
      </g>
    </svg>
  </AbsoluteFill>
}

registerRoot(() => <>
  <Composition id="Dune" component={Dune} width={1600} height={900} durationInFrames={210} fps={30} defaultProps={{brand:'ORVÈA',line:'把落日留在衣领'}}/>
  <Composition id="Sine" component={Sine} width={900} height={1600} durationInFrames={240} fps={30} defaultProps={{accent:'#e84b24'}}/>
</>)
