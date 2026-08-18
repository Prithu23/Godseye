function checkWater() {
    document.getElementById("result").innerHTML = "⏳ Checking satellite data...";
    const lat = document.getElementById("lat").value;
    const lon = document.getElementById("lon").value;
    fetch(`http://127.0.0.1:8000/check?lat=${lat}&lon=${lon}`)
        .then(res => res.json())
        .then(data => 
            {document.getElementById("result").innerHTML =`The final verdict is ${data.verdict} and the score is ${data.score.toFixed(2)}`
                    const fill = document.getElementById("meter-fill");
                    const col = (data.score / 0.4) * 100;
                    fill.style.width = `${col}%`;
                    if(data.score > 0.2){
                        fill.style.backgroundColor = "red";
                    }
                    else if (data.score > 0.05) {
                        fill.style.backgroundColor = "orange";
                    } else {
                        fill.style.backgroundColor = "green";
                    }
        });
}

document.getElementById("api").addEventListener("click", () => {
    checkWater();
})

document.getElementById("lon").addEventListener("keydown", (event) => {
    if(event.key === "Enter"){
        checkWater();
    }
})

const map = L.map('map').setView([12.9819, 77.6217], 12);
L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png').addTo(map);

map.on("click", (e)=> {
    document.getElementById("lat").value = e.latlng.lat
    document.getElementById("lon").value = e.latlng.lng
    checkWater();
})