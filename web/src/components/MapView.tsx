import { useEffect, useRef, useState } from 'react';
import maplibregl from 'maplibre-gl';
import type { Destination, LonLat, MapPoint } from '../types';
import { fmtMoney } from '../format';

interface Props {
  points: MapPoint[];
  selectedId: number | null;
  onSelect: (id: number) => void;
  searchPolygon: LonLat[] | null;
  destinations: Destination[];
  polygon: LonLat[] | null;
  drawing: boolean;
  onDrawDone: (ring: LonLat[] | null) => void;
}

const LONDON: [number, number] = [-0.12, 51.5];
const EMPTY: GeoJSON.FeatureCollection = { type: 'FeatureCollection', features: [] };

function pointsToGeoJSON(points: MapPoint[]): GeoJSON.FeatureCollection {
  return {
    type: 'FeatureCollection',
    features: points.map((p) => ({
      type: 'Feature',
      geometry: { type: 'Point', coordinates: [p.lon, p.lat] },
      properties: { id: p.id, score: p.score, rent: p.rent_pcm },
    })),
  };
}

function ringToFeature(ring: LonLat[], kind: string): GeoJSON.Feature {
  return { type: 'Feature', geometry: { type: 'Polygon', coordinates: [[...ring, ring[0]]] }, properties: { kind } };
}

export default function MapView(props: Props) {
  const el = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const [ready, setReady] = useState(false);
  const [verts, setVerts] = useState<LonLat[]>([]);
  const vertsRef = useRef<LonLat[]>([]);
  const propsRef = useRef(props);
  propsRef.current = props;
  const initialPoly = useRef(props.searchPolygon);

  const setV = (v: LonLat[]) => { vertsRef.current = v; setVerts(v); };
  const finish = (v: LonLat[]) => {
    propsRef.current.onDrawDone(v.length >= 3 ? v : null);
    setV([]);
  };

  // init map once
  useEffect(() => {
    if (!el.current) return;
    const poly = initialPoly.current;
    const map = new maplibregl.Map({
      container: el.current,
      style: 'https://tiles.openfreemap.org/styles/liberty',
      center: LONDON,
      zoom: 11,
      attributionControl: false,
    });
    if (poly && poly.length > 1) {
      const b = new maplibregl.LngLatBounds(poly[0], poly[0]);
      poly.forEach((c) => b.extend(c));
      map.fitBounds(b, { padding: 30, animate: false });
    }
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right');
    map.addControl(new maplibregl.AttributionControl({
      compact: false,
      customAttribution: ['Powered by TfL Open Data', '© OpenStreetMap contributors'],
    }));
    mapRef.current = map;

    const popup = new maplibregl.Popup({ closeButton: false, closeOnClick: false, offset: 8 });

    map.on('load', () => {
      map.addSource('search-poly', { type: 'geojson', data: EMPTY });
      map.addLayer({ id: 'search-poly-line', type: 'line', source: 'search-poly',
        paint: { 'line-color': '#475569', 'line-width': 1.5, 'line-dasharray': [3, 2] } });
      map.addSource('draw', { type: 'geojson', data: EMPTY });
      map.addLayer({ id: 'draw-fill', type: 'fill', source: 'draw', filter: ['==', ['get', 'kind'], 'poly'],
        paint: { 'fill-color': '#2563eb', 'fill-opacity': 0.12 } });
      map.addLayer({ id: 'draw-line', type: 'line', source: 'draw', filter: ['in', ['get', 'kind'], ['literal', ['poly', 'line']]],
        paint: { 'line-color': '#2563eb', 'line-width': 2 } });
      map.addLayer({ id: 'draw-verts', type: 'circle', source: 'draw', filter: ['==', ['get', 'kind'], 'vert'],
        paint: { 'circle-radius': 4, 'circle-color': '#fff', 'circle-stroke-color': '#2563eb', 'circle-stroke-width': 2 } });
      map.addSource('points', { type: 'geojson', data: EMPTY });
      map.addLayer({ id: 'points', type: 'circle', source: 'points', paint: {
        'circle-radius': 5,
        'circle-color': ['case', ['>=', ['coalesce', ['get', 'score'], -1], 0],
          ['interpolate', ['linear'], ['get', 'score'], 0, '#d73027', 50, '#fee08b', 100, '#1a9850'], '#3b82f6'],
        'circle-stroke-color': '#ffffff', 'circle-stroke-width': 1.5,
      } });
      map.addLayer({ id: 'selected', type: 'circle', source: 'points', filter: ['==', ['get', 'id'], -1], paint: {
        'circle-radius': 9,
        'circle-color': ['case', ['>=', ['coalesce', ['get', 'score'], -1], 0],
          ['interpolate', ['linear'], ['get', 'score'], 0, '#d73027', 50, '#fee08b', 100, '#1a9850'], '#3b82f6'],
        'circle-stroke-color': '#111827', 'circle-stroke-width': 3,
      } });

      const hover = (e: maplibregl.MapLayerMouseEvent) => {
        if (propsRef.current.drawing) return;
        const f = e.features?.[0];
        if (!f) return;
        map.getCanvas().style.cursor = 'pointer';
        const p = f.properties as { rent: number | null; score: number | null };
        const rent = p.rent === null || p.rent === undefined ? '–' : fmtMoney(Number(p.rent)) + ' pcm';
        const score = p.score === null || p.score === undefined ? '–' : Math.round(Number(p.score));
        const node = document.createElement('div');
        node.className = 'pop';
        node.textContent = `${rent} · score ${score}`;
        popup.setLngLat((f.geometry as GeoJSON.Point).coordinates as [number, number]).setDOMContent(node).addTo(map);
      };
      map.on('mousemove', 'points', hover);
      map.on('mouseleave', 'points', () => {
        if (!propsRef.current.drawing) map.getCanvas().style.cursor = '';
        popup.remove();
      });
      map.on('click', 'points', (e) => {
        if (propsRef.current.drawing) return;
        const f = e.features?.[0];
        if (f) propsRef.current.onSelect(Number((f.properties as { id: number }).id));
      });
      map.on('click', (e) => {
        if (!propsRef.current.drawing) return;
        setV([...vertsRef.current, [e.lngLat.lng, e.lngLat.lat]]);
      });
      map.on('dblclick', (e) => {
        if (!propsRef.current.drawing) return;
        e.preventDefault();
        // the two clicks of a double-click each added a vertex at the same spot; drop one
        const v = vertsRef.current.slice(0, -1);
        finish(v);
      });
      setReady(true);
    });

    return () => { map.remove(); mapRef.current = null; setReady(false); };
  }, []);

  // static overlays: crawl polygon + destination markers
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    const sp = props.searchPolygon;
    (map.getSource('search-poly') as maplibregl.GeoJSONSource).setData(
      sp && sp.length > 2 ? ringToFeature(sp, 'crawl') : EMPTY);
  }, [ready, props.searchPolygon]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    const markers = props.destinations.map((d) => {
      const node = document.createElement('div');
      node.className = 'dest-marker';
      node.innerHTML = '<span class="star">★</span><span class="dlabel"></span>';
      (node.querySelector('.dlabel') as HTMLElement).textContent = d.name;
      return new maplibregl.Marker({ element: node }).setLngLat([d.lon, d.lat]).addTo(map);
    });
    return () => markers.forEach((m) => m.remove());
  }, [ready, props.destinations]);

  // points
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    (map.getSource('points') as maplibregl.GeoJSONSource).setData(pointsToGeoJSON(props.points));
  }, [ready, props.points]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    map.setFilter('selected', ['==', ['get', 'id'], props.selectedId ?? -1]);
  }, [ready, props.selectedId]);

  // drawing mode
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    if (props.drawing) {
      map.doubleClickZoom.disable();
      map.getCanvas().style.cursor = 'crosshair';
      setV([]);
    } else {
      map.doubleClickZoom.enable();
      map.getCanvas().style.cursor = '';
    }
  }, [ready, props.drawing]);

  // draw layer content
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    const feats: GeoJSON.Feature[] = [];
    if (props.drawing) {
      if (verts.length > 1) feats.push({ type: 'Feature', geometry: { type: 'LineString', coordinates: verts }, properties: { kind: 'line' } });
      verts.forEach((v) => feats.push({ type: 'Feature', geometry: { type: 'Point', coordinates: v }, properties: { kind: 'vert' } }));
    } else if (props.polygon && props.polygon.length > 2) {
      feats.push(ringToFeature(props.polygon, 'poly'));
    }
    (map.getSource('draw') as maplibregl.GeoJSONSource).setData({ type: 'FeatureCollection', features: feats });
  }, [ready, props.drawing, props.polygon, verts]);

  const doFinish = () => finish(vertsRef.current);

  return (
    <div className="mapwrap">
      <div ref={el} className="map" />
      {props.drawing && (
        <div className="draw-bar">
          <span>{verts.length === 0 ? 'Click to add vertices' : `${verts.length} vertices`} (double-click to finish)</span>
          <button type="button" className="primary" disabled={verts.length < 3} onClick={doFinish}>Finish</button>
          <button type="button" onClick={() => { setV([]); props.onDrawDone(null); }}>Cancel</button>
        </div>
      )}
    </div>
  );
}
