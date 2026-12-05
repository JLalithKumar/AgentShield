import { useId } from 'react';

// Each drawing shares the same isometric plane and light direction.
function Plate({ x, y, w, d, h, top, face = '#35405b', side = '#212d46', stroke = '#9aabc0' }) {
  const points = [[x, y], [x+w, y+w*.47], [x+w-d, y+(w+d)*.47], [x-d, y+d*.47]];
  const [a,b,c,e] = points;
  const lower = ([u,v]) => [u,v+h];
  const polygon = corners => corners.map(p => p.join(',')).join(' ');
  return <g strokeWidth=".85" strokeLinejoin="round">
    <polygon points={polygon([e,c,lower(c),lower(e)])} fill={face} stroke={face}/>
    <polygon points={polygon([b,c,lower(c),lower(b)])} fill={side} stroke={side}/>
    <polygon points={polygon([a,b,c,e])} fill={top} stroke={stroke}/>
  </g>;
}

function Workbench({ metal }) {
  return <>
    <Plate x={179} y={62} w={105} d={116} h={8} top={metal}/>
    <g stroke="#adabff" fill="none" strokeWidth="2">
      <path d="m108 120 45 21 31-15m9-29 41 20-36 17m-39-53-31 15 33 16"/>
    </g>
    {[[143,63],[200,79],[145,107]].map(([x,y],i)=><g key={x}>
      <Plate x={x} y={y} w={42} d={34} h={12} top={i===1?'#8e83ff':'#8997af'} face="#576082" side="#424f69"/>
      <Plate x={x} y={y-5} w={36} d={29} h={4} top={i===1?'#6351d5':'#d7dced'} stroke="#d7d2ff"/>
      <path d={`m${x-14} ${y+8} 14 6 12-6m-18-3 9 4`} stroke={i===1?'white':'#69758f'} fill="none"/>
    </g>)}
    {Array.from({length:9},(_,i)=><path key={i} d={`m${79+i*7} ${125+i*3.29} 0 3`} stroke="#b7b9db"/>)}
  </>;
}
function Checkpoint({ metal }) {
  return <>
    <Plate x={180} y={95} w={94} d={92} h={7} top={metal}/>
    <path d="m99 142 39 18 41-20 34 16 42-21" stroke="#72cde9" fill="none" strokeWidth="2"/>
    {[13,0].map((shift,i)=><g key={shift} transform={`translate(${shift} ${-shift*.47})`}>
      <path d="m128 140 0-64 18-16 65 30 0 55-14 6-8-4V97l-41-19-6 5v52z" fill={i?'#50667c':'#8598ae'} stroke="#b5cfda"/>
      <path d="m128 76 13 7 7-5 41 19 8-7-51-24z" fill="#cadce8"/>
      <path d="m129 135 0-57 15-13 51 24v55" stroke="#63d5e9" fill="none" strokeWidth="2"/>
    </g>)}
    <path d="m162 84 24 9v17q0 15-14 20-17-14-17-31V82z" fill="#133a52" stroke="#7adcf4" strokeWidth="2"/>
    <path d="m162 103 6 7 12-12" fill="none" stroke="#b6f8ff" strokeWidth="3"/>
  </>;
}
function BankCards({ metal }) {
  return <>
    <Plate x={172} y={95} w={100} d={92} h={7} top={metal}/>
    <g transform="matrix(.98 .37 -.57 .68 139 65)">
      <rect width="135" height="83" rx="7" fill="#3f716e" stroke="#9abcb5" strokeWidth="2"/>
      <path d="M0 16h135v14H0" fill="#203e49"/>
    </g>
    <g transform="matrix(.99 .29 -.38 .78 126 43)">
      <rect x="1" y="4" width="133" height="84" rx="7" fill="#426564" stroke="#a2c4bc"/>
      <rect width="134" height="84" rx="7" fill="#183b43" stroke="#b3e6d7" strokeWidth="1.3"/>
      {Array.from({length:7},(_,i)=><path key={i} d={`M${56+i*8} 2q-20 42 34 79`} stroke="#598e88" strokeWidth=".9" fill="none"/>)}
      <rect x="14" y="34" width="20" height="15" rx="3" fill="#c7c39e"/>
      <path d="M14 41h20m-13-7v15m6-15v15" stroke="#716f60" strokeWidth="1"/>
      <path d="M13 66h28m4 0h17" stroke="#bbd7d0" strokeWidth="3"/>
      <path d="M15 18v-8l7 8v-8m4 0v9h5q5-2 0-4 5-2-1-5z" fill="none" stroke="#d5f5eb" strokeWidth="1.6"/>
    </g>
  </>;
}
const palettes = {
  studio: ['#e4dffd','#a89add','#6559a4',Workbench],
  shield: ['#d8ecf8','#91bace','#488299',Checkpoint],
  novabank: ['#dbece3','#a1c2af','#537c71',BankCards],
};
export default function WorkspaceArtwork({ id }) {
  const uid = useId();
  const [paper, shadow, ink, Drawing] = palettes[id];
  return <span className={'hub-art hub-art--'+id} aria-hidden="true">
    <svg viewBox="0 0 350 210" className="hub-art-svg" preserveAspectRatio="xMidYMid slice">
      <defs>
        <pattern id={uid+'grid'} width="38" height="36" patternUnits="userSpaceOnUse"><path d="m0 0 38 18L0 36m0-18L38 0m0 36L0 18" fill="none" stroke={ink} strokeWidth=".55" opacity=".24"/></pattern>
        <linearGradient id={uid+'metal'} x2=".85" y2="1"><stop stopColor="#acc0cd"/><stop offset=".48" stopColor="#65798c"/><stop offset="1" stopColor="#475771"/></linearGradient>
        <radialGradient id={uid+'shadow'}><stop stopColor={ink} stopOpacity=".6"/><stop offset="1" stopColor={shadow} stopOpacity="0"/></radialGradient>
      </defs>
      <rect width="350" height="210" fill={paper}/><rect width="350" height="210" fill={'url(#'+uid+'grid)'}/>
      <ellipse cx="179" cy="151" rx="129" ry="38" fill={'url(#'+uid+'shadow)'}/>
      <g className="hub-art-object"><Drawing metal={'url(#'+uid+'metal)'}/></g>
      <path d="M14 23v-8h8m306 0h8v8M14 187v8h8m306 0h8v-8" fill="none" stroke={ink} opacity=".62"/>
    </svg>
  </span>;
}
