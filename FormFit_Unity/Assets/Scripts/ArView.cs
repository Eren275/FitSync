using System;
using System.Collections;
using UnityEngine;

/// <summary>
/// Shows the camera picture and places 3D objects in it:
///  - on the printed marker: the coach demonstrating the selected exercise, or a turning dumbbell
///  - on every weight tracked by YOLO: a ring and its ID (no marker needed)
/// The world is drawn like the real camera sees it and mirrored at the end, because
/// people expect to see themselves as in a mirror.
/// </summary>
public class ArView : MonoBehaviour
{
    public HubClient hub;
    public Camera worldCamera;
    public Renderer background;
    public Transform anchor;
    public CoachFigure coach;
    public Material plateMaterial, handleMaterial, ringMaterial;

    const float BackgroundDistance = 12f;
    const float CoachScale = 0.17f;          // about 25 cm tall
    float turn;
    const float MarkerMemory = 0.7f;         // seconds the object stays when the marker is covered

    Texture2D picture;
    RenderTexture target;
    ArState state = new ArState();
    Transform dumbbell;
    readonly Transform[] rings = new Transform[4];
    readonly TrackedObject[] ringData = new TrackedObject[4];
    float markerSeen = -10, aspect = 16f / 9f;
    bool placed;
    Vector3 goalPos;
    Quaternion goalRot = Quaternion.identity;

    void Start()
    {
        Application.runInBackground = true;
        Application.targetFrameRate = 60;
        picture = new Texture2D(2, 2, TextureFormat.RGB24, false);
        background.material.mainTexture = picture;
        dumbbell = Dumbbell.Build(anchor, plateMaterial, handleMaterial, 0.16f);
        for (int i = 0; i < rings.Length; i++) rings[i] = Ring();
        MakeTarget();
        anchor.gameObject.SetActive(false);
        string[] args = Environment.GetCommandLineArgs();
        for (int i = 0; i < args.Length - 2; i++)
            if (args[i] == "-shot") StartCoroutine(Shot(args[i + 1], float.Parse(args[i + 2])));
    }

    Transform Ring()
    {
        var root = new GameObject("ring").transform;
        for (int i = 0; i < 24; i++)
        {
            var g = GameObject.CreatePrimitive(PrimitiveType.Sphere);
            Destroy(g.GetComponent<Collider>());
            g.GetComponent<Renderer>().sharedMaterial = ringMaterial;
            g.transform.SetParent(root, false);
            float a = i * Mathf.PI * 2 / 24;
            g.transform.localPosition = new Vector3(Mathf.Cos(a), 0, Mathf.Sin(a));
            g.transform.localScale = Vector3.one * (i % 2 == 0 ? 0.16f : 0.08f);
        }
        root.gameObject.SetActive(false);
        return root;
    }

    void MakeTarget()
    {
        int h = Mathf.Max(360, Screen.height);
        target = new RenderTexture(Mathf.RoundToInt(h * aspect), h, 24) { antiAliasing = 4 };
        worldCamera.targetTexture = target;
        worldCamera.aspect = aspect;
    }

    void Update()
    {
        ArState s = hub.TakeState();
        if (s != null) state = s;
        FrameMessage f = hub.TakeFrame();
        if (f != null) UseFrame(f);

        bool visible = placed && Time.time - markerSeen < MarkerMemory;
        anchor.gameObject.SetActive(visible);
        if (visible)
        {
            float k = 1 - Mathf.Exp(-18 * Time.deltaTime);         // smooths marker jitter
            anchor.localPosition = Vector3.Lerp(anchor.localPosition, goalPos, k);
            anchor.localRotation = Quaternion.Slerp(anchor.localRotation, goalRot, k);
            bool showCoach = state.rule != "" && state.screen != "S01" && state.screen != "S02" && state.screen != "S03";
            coach.gameObject.SetActive(showCoach);
            dumbbell.gameObject.SetActive(!showCoach);
            coach.rule = showCoach ? state.rule : coach.rule;
            coach.cue = state.screen == "S08" ? state.cue : "";
            turn = Mathf.MoveTowardsAngle(turn, state.yaw, 360 * Time.deltaTime);      // pinch gesture
            coach.transform.localScale = Vector3.one * CoachScale;
            coach.transform.localPosition = new Vector3(0, 0.05f, 0);
            // side view for the deadlift, so the straight back is visible
            coach.transform.localRotation = Quaternion.Euler(0, (state.rule == "hinge" ? 70 : 0) + (Mathf.Abs(turn) > 1 ? turn : state.rule == "hinge" ? 0 : 20 * Mathf.Sin(Time.time * 0.5f)), 0);
            dumbbell.localPosition = new Vector3(0, 0.13f + 0.01f * Mathf.Sin(Time.time * 2), 0);
            dumbbell.localRotation = Quaternion.Euler(0, 35 * Mathf.Sin(Time.time * 1.2f), 12);
        }
        PlaceRings();
    }

    void UseFrame(FrameMessage f)
    {
        picture.LoadImage(Convert.FromBase64String(f.jpg));
        if (f.h > 0 && Mathf.Abs((float)f.w / f.h - aspect) > 0.01f)
        {
            aspect = (float)f.w / f.h;
            MakeTarget();
        }
        float tanH = Mathf.Tan((f.hfov > 1 ? f.hfov : 70) * 0.5f * Mathf.Deg2Rad);
        worldCamera.fieldOfView = 2 * Mathf.Atan(tanH / aspect) * Mathf.Rad2Deg;
        background.transform.localPosition = new Vector3(0, 0, BackgroundDistance);
        // the JPEG is mirrored; a negative width turns it back to the real camera view
        background.transform.localScale = new Vector3(-2 * tanH * BackgroundDistance, 2 * tanH / aspect * BackgroundDistance, 1);
        if (f.markers == null) return;
        foreach (MarkerPose m in f.markers)
        {
            if (m.pos == null || m.pos.Length < 3) continue;
            goalPos = new Vector3(m.pos[0], m.pos[1], m.pos[2]);
            Vector3 normal = new Vector3(m.normal[0], m.normal[1], m.normal[2]);
            Vector3 up = new Vector3(m.up[0], m.up[1], m.up[2]);
            // marker held up or on a wall: stand along its up side; lying on a table: stand on it
            goalRot = normal.y > 0.75f ? Quaternion.LookRotation(-up, normal) : Quaternion.LookRotation(normal, up);
            if (!placed || Time.time - markerSeen > MarkerMemory)
            {
                anchor.localPosition = goalPos;
                anchor.localRotation = goalRot;
            }
            placed = true;
            markerSeen = Time.time;
            break;
        }
    }

    void PlaceRings()
    {
        int n = state.objects == null ? 0 : Mathf.Min(state.objects.Length, rings.Length);
        for (int i = 0; i < rings.Length; i++)
        {
            ringData[i] = i < n ? state.objects[i] : null;
            rings[i].gameObject.SetActive(i < n && !state.objects[i].hidden);
            if (i >= n) continue;
            TrackedObject o = state.objects[i];
            const float depth = 2f;
            float halfH = depth * Mathf.Tan(worldCamera.fieldOfView * 0.5f * Mathf.Deg2Rad), halfW = halfH * aspect;
            // x is measured in the mirrored picture
            rings[i].localPosition = new Vector3((1 - 2 * o.x) * halfW, (1 - 2 * o.y) * halfH, depth);
            rings[i].localRotation = Quaternion.Euler(-20, Time.time * 70, 0);
            rings[i].localScale = Vector3.one * Mathf.Max(o.w * halfW, o.h * halfH) * 1.15f;
        }
    }

    void OnGUI()
    {
        float k = Screen.height / 720f;
        float w = Mathf.Min(Screen.width, Screen.height * aspect), h = w / aspect;
        var view = new Rect((Screen.width - w) / 2, (Screen.height - h) / 2, w, h);
        GUI.DrawTexture(new Rect(0, 0, Screen.width, Screen.height), Texture2D.blackTexture);
        GUI.DrawTextureWithTexCoords(view, target, new Rect(1, 0, -1, 1), false);   // mirror

        var small = new GUIStyle(GUI.skin.label) { fontSize = Mathf.RoundToInt(20 * k), normal = { textColor = Color.white } };
        var big = new GUIStyle(small) { fontSize = Mathf.RoundToInt(40 * k), fontStyle = FontStyle.Bold };
        foreach (TrackedObject o in ringData)
        {
            if (o == null) continue;
            var r = new Rect(view.x + (o.x - o.w / 2) * w, view.y + (o.y - o.h / 2) * h - 42 * k, 150 * k, 30 * k);
            Box(r, o.hidden ? new Color(0.3f, 0.35f, 0.45f, 0.9f) : new Color(0.06f, 0.37f, 0.35f, 0.9f));
            GUI.Label(new Rect(r.x + 8 * k, r.y, r.width, r.height), o.hidden ? o.id + " hidden" : o.id, small);
        }
        string line = !hub.Connected ? "Waiting for FITSYNC: start run_all.py"
            : picture.width < 8 ? "Waiting for the camera"
            : !anchor.gameObject.activeSelf ? "Show the printed marker to the camera"
            : coach.gameObject.activeSelf ? state.exercise : "Your equipment";
        Box(new Rect(view.x + 20 * k, view.y + 20 * k, 560 * k, 40 * k), new Color(0.04f, 0.07f, 0.13f, 0.8f));
        GUI.Label(new Rect(view.x + 34 * k, view.y + 24 * k, 540 * k, 34 * k), line, small);
        bool active = state.screen == "S07" || state.screen == "S08" || state.screen == "S09";
        if (active)
        {
            Box(new Rect(view.xMax - 190 * k, view.y + 20 * k, 170 * k, 64 * k), new Color(0.04f, 0.07f, 0.13f, 0.8f));
            GUI.Label(new Rect(view.xMax - 174 * k, view.y + 24 * k, 160 * k, 56 * k), state.reps + " / " + state.target, big);
        }
        if ((state.screen == "S08" || state.cue == "tired") && state.cue_text != "")
        {
            var cue = new GUIStyle(big) { alignment = TextAnchor.MiddleCenter, normal = { textColor = new Color(0.04f, 0.07f, 0.13f) } };
            var r = new Rect(view.x + 60 * k, view.yMax - 100 * k, w - 120 * k, 72 * k);
            Box(r, new Color(0.94f, 0.75f, 0.31f, 0.95f));
            GUI.Label(r, state.cue_text, cue);
        }
    }

    static void Box(Rect r, Color c)
    {
        Color old = GUI.color;
        GUI.color = c;
        GUI.DrawTexture(r, Texture2D.whiteTexture);
        GUI.color = old;
    }

    // used by the automatic test: FITSYNC_AR.exe -shot picture.png 5
    IEnumerator Shot(string path, float seconds)
    {
        yield return new WaitForSeconds(seconds);
        yield return new WaitForEndOfFrame();
        Texture2D t = ScreenCapture.CaptureScreenshotAsTexture();
        System.IO.File.WriteAllBytes(path, t.EncodeToPNG());
        Application.Quit();
    }
}
