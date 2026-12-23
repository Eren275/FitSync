using System.IO;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

/// <summary>Menu FITSYNC: creates the AR scene and builds the Windows program.</summary>
public static class ArBuild
{
    const string ScenePath = "Assets/Scenes/FormFitAR.unity";

    static Material Make(string name, string shader, Color c, float smooth = 0.4f)
    {
        Directory.CreateDirectory("Assets/Materials");
        string path = "Assets/Materials/" + name + ".mat";
        AssetDatabase.DeleteAsset(path);
        var m = new Material(Shader.Find(shader)) { color = c };
        if (m.HasProperty("_Glossiness")) m.SetFloat("_Glossiness", smooth);
        AssetDatabase.CreateAsset(m, path);
        return m;
    }

    [MenuItem("FITSYNC/1. Create AR scene")]
    public static void CreateScene()
    {
        var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
        RenderSettings.ambientMode = UnityEngine.Rendering.AmbientMode.Flat;
        RenderSettings.ambientLight = new Color(0.55f, 0.58f, 0.62f);

        var teal = Make("Body", "Standard", new Color(0.18f, 0.83f, 0.75f));
        var white = Make("Joint", "Standard", new Color(0.92f, 0.94f, 0.96f));
        var dark = Make("Weight", "Standard", new Color(0.36f, 0.45f, 0.62f), 0.6f);
        var amber = Make("Alert", "Standard", new Color(1f, 0.62f, 0.1f));
        var ring = Make("Ring", "Unlit/Color", new Color(0.18f, 0.83f, 0.75f));
        var video = Make("Video", "Unlit/Texture", Color.white);

        var cam = new GameObject("World Camera").AddComponent<Camera>();
        cam.tag = "MainCamera";
        cam.clearFlags = CameraClearFlags.SolidColor;
        cam.backgroundColor = Color.black;
        cam.nearClipPlane = 0.05f;
        cam.farClipPlane = 30f;

        var sun = new GameObject("Light").AddComponent<Light>();
        sun.type = LightType.Directional;
        sun.intensity = 0.9f;
        sun.transform.rotation = Quaternion.Euler(40, 25, 0);

        // two-sided quad: the negative width used to un-mirror the picture turns it around
        var quad = new GameObject("Camera Picture");
        quad.AddComponent<MeshFilter>().sharedMesh = DoubleQuad();
        var r = quad.AddComponent<MeshRenderer>();
        r.sharedMaterial = video;

        var anchor = new GameObject("Marker Anchor").transform;
        var coach = new GameObject("Coach").AddComponent<CoachFigure>();
        coach.transform.SetParent(anchor, false);
        coach.bodyMaterial = teal; coach.jointMaterial = white; coach.weightMaterial = dark; coach.alertMaterial = amber;

        var main = new GameObject("FITSYNC AR");
        var view = main.AddComponent<ArView>();
        view.hub = main.AddComponent<HubClient>();
        view.worldCamera = cam;
        view.background = r;
        view.anchor = anchor;
        view.coach = coach;
        view.plateMaterial = dark; view.handleMaterial = white; view.ringMaterial = ring;

        var screen = new GameObject("Screen Camera").AddComponent<Camera>();   // clears the window; OnGUI draws on top
        screen.cullingMask = 0;
        screen.clearFlags = CameraClearFlags.SolidColor;
        screen.backgroundColor = Color.black;
        screen.depth = 10;

        Directory.CreateDirectory("Assets/Scenes");
        EditorSceneManager.SaveScene(scene, ScenePath);
        EditorBuildSettings.scenes = new[] { new EditorBuildSettingsScene(ScenePath, true) };
        AssetDatabase.SaveAssets();
        Debug.Log("FITSYNC AR scene created");
    }

    static Mesh DoubleQuad()
    {
        const string path = "Assets/Materials/DoubleQuad.asset";
        AssetDatabase.DeleteAsset(path);
        var m = new Mesh
        {
            vertices = new[] { new Vector3(-.5f, -.5f), new Vector3(.5f, -.5f), new Vector3(.5f, .5f), new Vector3(-.5f, .5f) },
            uv = new[] { new Vector2(0, 0), new Vector2(1, 0), new Vector2(1, 1), new Vector2(0, 1) },
            triangles = new[] { 0, 2, 1, 0, 3, 2, 0, 1, 2, 0, 2, 3 }
        };
        m.RecalculateBounds();
        AssetDatabase.CreateAsset(m, path);
        return m;
    }

    [MenuItem("FITSYNC/2. Build Windows program")]
    public static void Build()
    {
        CreateScene();
        PlayerSettings.productName = "FITSYNC_AR";
        PlayerSettings.companyName = "FITSYNC";
        PlayerSettings.fullScreenMode = FullScreenMode.Windowed;
        PlayerSettings.defaultScreenWidth = 1280;
        PlayerSettings.defaultScreenHeight = 720;
        PlayerSettings.resizableWindow = true;
        PlayerSettings.runInBackground = true;
        var report = BuildPipeline.BuildPlayer(EditorBuildSettings.scenes, "Build/FITSYNC_AR.exe",
            BuildTarget.StandaloneWindows64, BuildOptions.None);
        Debug.Log("FITSYNC build: " + report.summary.result);
        if (Application.isBatchMode)
            EditorApplication.Exit(report.summary.result == UnityEditor.Build.Reporting.BuildResult.Succeeded ? 0 : 1);
    }
}
