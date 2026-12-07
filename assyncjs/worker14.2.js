self.onmessage= ({data:buffer}) =>
{
    const view = new Int32Array(buffer);
    Atomics.wait(view,0,0);
    Atomics.store(view,0,0);

    let x = 10000;
    while ( x > 0) {
        view[1]=view[1]-1;
        x--;
    }
    Atomics.store(view,0,1);
    Atomics.notify(view,0,1);

}










