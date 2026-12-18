// Darkfield Start artwork. The specimen canvas and its capture stream are separate.
// A centric diatom, drawn once at high resolution. Decorative, never used as input.
export function drawDiatom(c: HTMLCanvasElement) {
  c.width = 1440;
  c.height = 780;
  const g=c.getContext('2d')!, tau=Math.PI*2;
  if (!g) return;
  let seed=104;
  const rand=()=>((seed=Math.imul(1664525,seed)+1013904223>>>0)/4294967296);
  g.setTransform(3,0,0,3,720,390);
  function bead(x:number,y:number,r:number,col:string|CanvasGradient){g.fillStyle=col;g.beginPath();g.arc(x,y,r,0,tau);g.fill()}
  function ring(r:number,w:number,col:string,start=0,end=tau){
    g.beginPath();g.arc(0,0,r,start,end);g.strokeStyle=col;g.lineWidth=w;g.stroke()
  }
  function stroke(x1:number,y1:number,x2:number,y2:number,w:number,col:string){
    g.strokeStyle=col;g.lineWidth=w;g.beginPath();g.moveTo(x1,y1);g.lineTo(x2,y2);g.stroke()
  }
  function haze(x:number,y:number,r:number,colors:string[]){
    const gradient=g.createRadialGradient(x,y,0,x,y,r);
    colors.forEach((col,i)=>gradient.addColorStop(i/(colors.length-1),col));
    bead(x,y,r,gradient)
  }
  g.globalCompositeOperation='lighter';
  haze(0,0,129,['#dd8c3018','#ea9f3819','#dc922b00']);
  g.save();g.scale(1.75,.94);haze(0,0,125,['#ffac3922','#b577290f','#ecb65e00']);g.restore();
  for(let i=0;i<770;i++){
    const r=77+Math.pow(rand(),1.6)*145,a=rand()*tau,x=r*Math.cos(a),y=r*Math.sin(a)*.74;
    if(Math.abs(y)>118||Math.hypot(x,y)<83)continue;
    const t=rand()**4,fade=Math.min(1,(118-Math.abs(y))/45,(225-r)/65)
    g.globalAlpha=(.07+.65*rand())*fade;
    bead(x,y,.2+.78*t,'#f8d19b');
    if(t>.76)haze(x,y,t*5,['#e9aa5780','#ffe6a600'])
  }
  g.globalAlpha=1
  // Engraved reference marks outside the glass.
  for(let i=0;i<120;i++){
    const a=i*tau/120,isAxis=i%30===0,major=i%5===0;
    g.save();g.rotate(a);stroke(105,0,105+(isAxis?10:major?5:1.5),0,isAxis?1:.65,major?'#e6c69172':'#e7c37b40');g.restore()
  }
  for(let i=0;i<4;i++){
    const a=i*tau/4;ring(101,.6,'#dec9a232',a+.07,a+tau/4-.07);
    bead(Math.cos(a)*101,Math.sin(a)*101,1.1,'#fad99ca1')
  }
  g.globalCompositeOperation='source-over';
  haze(0,0,85,['#211d18','#352819','#1a1a16','#483620','#292215','#33291e']);
  g.globalCompositeOperation='lighter';
  // Alternating sectors, branching striae and concentric chains of pores.
  for(let k=0;k<24;k++){
    g.save();g.rotate(k*tau/24);
    const light=.67+.28*Math.sin(k*1.7);
    g.globalAlpha=light;
    for(let l=0;l<15;l++){
      let a=(l+.3)*tau/360;
      g.save();g.rotate(a);
      stroke(8,0,80,0,.24,l%5===0?'#ffdb9277':'#efc07740');
      g.restore()
    }
    for(let j=0;j<19;j++){
      const r=14+j*3.43;
      const n=Math.floor(1+j*.315)+(k%2===0&&j<11?1:0);
      for(let l=0;l<n;l++){
        let a=(l+.5)*tau/(24*n)+(rand()-.5)*.014;
        let x=(r+(rand()-.5)*.45)*Math.cos(a),y=r*Math.sin(a);
        const d=1.27+.27*Math.sin(j*.68)+(rand()-.5)*.4;
        g.globalAlpha=(.4+.5*rand())*(k%2?.71:1)*(.8+.23*Math.cos(j*.7+k*2));
        g.beginPath();g.arc(x,y,d,0,tau);g.lineWidth=.56;g.strokeStyle='#ffcf80';g.stroke();
        bead(x-.35,y-.64,.57,'#ffe3ac');
        bead(x,y,.45,'#8eab9766');
      }
    }
    g.globalAlpha=.8;
    stroke(10,0,78,0,.77,'#e9b867a5');
    stroke(35,.94,78,1.25,.42,'#fcdfa85e');
    g.beginPath(); g.moveTo(11,0);g.quadraticCurveTo(32,7,56,0);g.quadraticCurveTo(31,-7,11,0);
    g.lineWidth=.58;g.strokeStyle='#ffcf8597';g.stroke();
    bead(74,0,1,'#ffdb8c');
    bead(18,0,.72,'#f6f5c1');
    g.restore()
  }
  for(let i=0;i<440;i++){
    g.save();g.rotate(tau*i/440);g.globalAlpha=.38+rand()*.62;
    stroke(77+rand(),0,83.5,0,i%4?.43:.78,'#f7bf72');
    if(i%4===0)bead(80,0,1,'#ffd18e')
    if(i%10===0)stroke(82.5,0,86+rand()*2.5,0,.5,'#fcd9a0');
    g.restore()
  }
  for(const [r,w,alpha] of [[4,.5,.44],[7,1,.4],[11,.7,.52],[13.2,.52,.5],[75.5,.55,.56],[77,1,.45],[81,1,.5],[83,.55,.8],[85,.92,.45]]){
    g.globalAlpha=alpha;ring(r,w,'#ffe4b1')
  }
  g.globalAlpha=1;
  for(let i=0;i<32;i++){
    const a=tau*i/32;bead(Math.cos(a)*9.4,Math.sin(a)*9.4,.7,'#ffc25e')
  }
  for(let i=0;i<4200;i++){
    let r=Math.sqrt(rand())*85,a=rand()*tau;
    g.globalAlpha=rand()*.58;bead(Math.cos(a)*r,Math.sin(a)*r,.1+rand()*.47,'#ffe7b4')
  }
  g.globalAlpha=.7;
  for(const [x,y,r] of [[-47,-61,31],[59,48,24],[23,-27,12],[-3,83,8],[-61,9,12]]){
    haze(x,y,r,['#ffeac17c','#ffbe5944','#e8984200'])
  }
  g.globalAlpha=.58;ring(84,1.5,'#ffecc5',3.53,4.7);ring(84,1,'#fff1c7',.1,.99);
  haze(0,0,16,['#ffc770b5','#fcc57936','#fbb96600']);
}
export function welcomeWave(){
  let lines='';
  for(let n=0;n<24;n++){
    let path='';
    for(let i=0;i<=106;i++){
      const t=i/106,b=n/23,env=Math.sin(t*Math.PI)**2,
        y=27+env*(Math.sin(t*8.6+b*3.9)*17+Math.sin(t*11-b*3.6)*5);
      path+=(i?'L':'M')+i+' '+y.toFixed(2)
    }
    lines+='<path d="'+path+'" opacity="'+(.2+.58*Math.abs(n/23-.5))+'"/>'
  }
  return '<svg class="welcome-wave" aria-hidden="true" viewBox="-2 0 110 54" fill="none" stroke="var(--mm-selection)" stroke-width=".78">'+lines+'</svg>'
}
