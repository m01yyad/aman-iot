/**
 * Face recognition MVP (runs entirely in this browser tab).
 *
 * Uses @vladmandic/face-api with three small models served from
 * /models/face. A face is reduced to a 128-number descriptor; two faces
 * "match" when the Euclidean distance between descriptors is below
 * MATCH_THRESHOLD. No images are stored or sent anywhere: only the
 * descriptor of a registered child is saved in the local database.
 */

type FaceApi = typeof import("@vladmandic/face-api");

export const MATCH_THRESHOLD = 0.5; // stricter than face-api's 0.6 default: fewer false matches
const MODEL_URL = `${import.meta.env.BASE_URL}models/face`;

let loading: Promise<FaceApi> | null = null;

/** Load the library and models once (about 7 MB, cached by the browser). */
export function loadFaceApi(): Promise<FaceApi> {
  if (!loading) {
    loading = (async () => {
      const faceapi = await import("@vladmandic/face-api");
      // tf.ready() exists at runtime but is missing from face-api's bundled typings
      await (faceapi.tf as unknown as { ready?: () => Promise<void> }).ready?.();
      await Promise.all([
        faceapi.nets.tinyFaceDetector.loadFromUri(MODEL_URL),
        faceapi.nets.faceLandmark68Net.loadFromUri(MODEL_URL),
        faceapi.nets.faceRecognitionNet.loadFromUri(MODEL_URL),
      ]);
      return faceapi;
    })();
    loading.catch(() => {
      loading = null; // allow a retry after a failure
    });
  }
  return loading;
}

export interface DetectedFace {
  box: { x: number; y: number; width: number; height: number };
  descriptor: Float32Array;
  score: number;
}

export async function detectFaces(video: HTMLVideoElement): Promise<DetectedFace[]> {
  const faceapi = await loadFaceApi();
  const results = await faceapi
    .detectAllFaces(video, new faceapi.TinyFaceDetectorOptions({ inputSize: 416, scoreThreshold: 0.5 }))
    .withFaceLandmarks()
    .withFaceDescriptors();
  return results.map((r) => ({
    box: { x: r.detection.box.x, y: r.detection.box.y, width: r.detection.box.width, height: r.detection.box.height },
    descriptor: r.descriptor,
    score: r.detection.score,
  }));
}

export interface RegisteredFace {
  child_id: number;
  child_code: string;
  display_name: string;
  descriptor: number[];
}

export function distance(a: ArrayLike<number>, b: ArrayLike<number>): number {
  let sum = 0;
  for (let i = 0; i < a.length; i++) {
    const d = a[i] - b[i];
    sum += d * d;
  }
  return Math.sqrt(sum);
}

/** Closest registered face, or null when there are none. */
export function nearestFace(descriptor: ArrayLike<number>, faces: RegisteredFace[]): { face: RegisteredFace; distance: number } | null {
  let best: { face: RegisteredFace; distance: number } | null = null;
  for (const face of faces) {
    const d = distance(descriptor, face.descriptor);
    if (!best || d < best.distance) best = { face, distance: d };
  }
  return best;
}

export function bestMatch(descriptor: ArrayLike<number>, faces: RegisteredFace[], threshold = MATCH_THRESHOLD): { face: RegisteredFace; distance: number } | null {
  const best = nearestFace(descriptor, faces);
  return best && best.distance < threshold ? best : null;
}

const THRESHOLD_KEY = "aman.faceThreshold";

export function getThreshold(): number {
  const v = Number(localStorage.getItem(THRESHOLD_KEY));
  return v >= 0.3 && v <= 0.7 ? v : MATCH_THRESHOLD;
}

export function saveThreshold(v: number): void {
  localStorage.setItem(THRESHOLD_KEY, String(v));
}

export function averageDescriptor(samples: Float32Array[]): number[] {
  const out = new Array<number>(samples[0].length).fill(0);
  for (const s of samples) for (let i = 0; i < s.length; i++) out[i] += s[i] / samples.length;
  return out;
}

// ---------------------------------------------------------------- cameras
/** Demonstration camera positions on the map. All three use the laptop webcam. */
export type CameraId = "A" | "B" | "C";

export const CAMERAS: { id: CameraId; x: number; y: number; stationIdx: number; place: string }[] = [
  { id: "A", x: 310, y: 535, stationIdx: 0, place: "Courtyard · near Station A" },
  { id: "B", x: 885, y: 535, stationIdx: 1, place: "Courtyard · near Station B" },
  { id: "C", x: 600, y: 150, stationIdx: 2, place: "Prayer hall · near Station C" },
];

const CAMERA_KEY = "aman.camera";

export function getSelectedCamera(): CameraId {
  const v = localStorage.getItem(CAMERA_KEY);
  return v === "B" || v === "C" ? v : "A";
}

export function setSelectedCamera(id: CameraId): void {
  localStorage.setItem(CAMERA_KEY, id);
}
