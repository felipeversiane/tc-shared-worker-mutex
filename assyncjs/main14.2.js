if (!crossOriginIsolated) {
    throw new Error("Não é possível usar SAB!!")
}
const worker = new Worker('worker14.2.js');
const worker2 = new Worker('worker14.2.js');
const worker3 = new Worker('worker14.2.js');
const worker4 = new Worker('worker14.2.js');
const worker5 = new Worker('worker14.2.js');
const worker6 = new Worker('worker14.2.js');
const worker7 = new Worker('worker14.2.js');
const worker8 = new Worker('worker14.2.js');
const worker9 = new Worker('worker14.2.js');
const buffer = new SharedArrayBuffer(1024);
const view = new Int32Array(buffer);
console.log('now', view[1]);
Atomics.store(view,0,0);
worker.postMessage(buffer);
worker2.postMessage(buffer);
worker3.postMessage(buffer);
worker4.postMessage(buffer);
worker5.postMessage(buffer);
worker6.postMessage(buffer);
worker7.postMessage(buffer);
worker8.postMessage(buffer);
worker9.postMessage(buffer);
let x = 90000;
while ( x > 0) {
    view[1]=view[1]+1;
    x--;
}
Atomics.store(view,0,1);
Atomics.notify(view,0);

setTimeout( ()=>{
    console.log('then',view[1]);
    }
,1000)
