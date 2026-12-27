document.addEventListener('submit',e=>{const s=e.target.dataset.onay;if(s&&!confirm(s))e.preventDefault()});
document.addEventListener('change',e=>{if(e.target.matches('.oto'))e.target.form.submit()});
document.addEventListener('click',e=>{if(e.target.id==='menuac')document.getElementById('menu').classList.toggle('acik');if(e.target.id==='yazdir')print()});
const ara=document.getElementById('menuara');
if(ara)ara.addEventListener('input',()=>{const q=ara.value.toLocaleLowerCase('tr');document.querySelectorAll('.bolum').forEach(b=>{const t=b.querySelector('h2').textContent.toLocaleLowerCase('tr').includes(q);let n=0;b.querySelectorAll('li').forEach(l=>{l.hidden=!(t||l.textContent.toLocaleLowerCase('tr').includes(q));n+=!l.hidden});b.hidden=!n})});
