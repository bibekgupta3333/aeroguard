import { useState } from "react";
import { TileLayer } from "react-leaflet";

export function TileBackdrop() {
  const [unavailable, setUnavailable] = useState(false);
  return (
    <>
      <TileLayer
        url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        attribution={
          '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
        }
        eventHandlers={{
          tileerror: () => setUnavailable(true),
          tileload: () => setUnavailable(false),
        }}
      />
      {unavailable && <div className="tile-warning">Basemap tiles unavailable</div>}
    </>
  );
}
