using UnityEngine;

/// <summary>
/// A small 3D coach built from simple shapes. It demonstrates the selected exercise with the
/// same joint positions as the Python demo (tools/synthetic.py). Height is about 1.5 units.
/// Local axes: x = to the side, y = up, z = the direction the coach looks at.
/// </summary>
public class CoachFigure : MonoBehaviour
{
    public Material bodyMaterial, jointMaterial, weightMaterial, alertMaterial;
    public string rule = "squat";
    public string cue = "";
    public bool holdWeight = true;

    enum J { Head, LSh, RSh, LEl, REl, LWr, RWr, LHip, RHip, LKn, RKn, LAn, RAn }
    static readonly int[,] Bones =
    {
        { 1, 2 }, { 1, 3 }, { 3, 5 }, { 2, 4 }, { 4, 6 }, { 1, 7 }, { 2, 8 }, { 7, 8 },
        { 7, 9 }, { 9, 11 }, { 8, 10 }, { 10, 12 }
    };

    readonly Vector3[] p = new Vector3[13];
    Transform[] bones, joints;
    Transform weightA, weightB, arrowL, arrowR;

    void Start()
    {
        bones = new Transform[Bones.GetLength(0)];
        for (int i = 0; i < bones.Length; i++) bones[i] = Shape(PrimitiveType.Cylinder, bodyMaterial, "bone");
        joints = new Transform[13];
        for (int i = 0; i < 13; i++)
        {
            joints[i] = Shape(PrimitiveType.Sphere, i == 0 ? bodyMaterial : jointMaterial, "joint");
            joints[i].localScale = Vector3.one * (i == 0 ? 0.22f : 0.10f);
        }
        weightA = Dumbbell.Build(transform, weightMaterial, jointMaterial, 0.30f);
        weightB = Dumbbell.Build(transform, weightMaterial, jointMaterial, 0.30f);
        arrowL = Arrow(); arrowR = Arrow();
    }

    Transform Shape(PrimitiveType type, Material m, string n)
    {
        var g = GameObject.CreatePrimitive(type);
        g.name = n;
        Destroy(g.GetComponent<Collider>());
        g.GetComponent<Renderer>().sharedMaterial = m;
        g.transform.SetParent(transform, false);
        return g.transform;
    }

    Transform Arrow()
    {
        var root = new GameObject("arrow").transform;
        root.SetParent(transform, false);
        Transform shaft = Shape(PrimitiveType.Cube, alertMaterial, "shaft");
        shaft.SetParent(root, false);
        shaft.localScale = new Vector3(0.20f, 0.05f, 0.05f);
        for (int s = -1; s <= 1; s += 2)
        {
            Transform tip = Shape(PrimitiveType.Cube, alertMaterial, "tip");
            tip.SetParent(root, false);
            tip.localPosition = new Vector3(0.08f, 0.035f * s, 0);
            tip.localRotation = Quaternion.Euler(0, 0, -45 * s);
            tip.localScale = new Vector3(0.13f, 0.05f, 0.05f);
        }
        return root;
    }

    static Vector3 V(float x, float down, float z) { return new Vector3(x, 0.93f - down, z); }

    /// <summary>phase 0 = start position, 1 = deepest point.</summary>
    void Pose(float t)
    {
        p[0] = V(0, -0.62f, 0);
        for (int k = 0; k < 2; k++)
        {
            float s = k == 0 ? 1 : -1;
            p[1 + k] = V(0.19f * s, -0.48f, 0); p[3 + k] = V(0.21f * s, -0.20f, 0); p[5 + k] = V(0.22f * s, 0.06f, 0);
            p[7 + k] = V(0.11f * s, 0, 0); p[9 + k] = V(0.11f * s, 0.45f, 0); p[11 + k] = V(0.12f * s, 0.88f, 0);
        }
        switch (rule)
        {
            case "squat":
            case "box_squat":
                float d = rule == "box_squat" ? 0.65f * t : t;
                for (int k = 0; k < 2; k++)
                {
                    float s = k == 0 ? 1 : -1;
                    p[1 + k] = V(0.19f * s, -0.48f + 0.30f * d, -0.10f * d);
                    p[3 + k] = V(0.16f * s, -0.22f + 0.30f * d, 0.14f - 0.10f * d);
                    p[5 + k] = V(0.06f * s, -0.34f + 0.30f * d, 0.24f - 0.10f * d);
                    p[7 + k] = V(0.11f * s, 0.33f * d, -0.35f * d);
                    p[9 + k] = V((0.11f + 0.05f * d) * s, 0.45f + 0.03f * d, 0.15f * d);
                }
                p[0] = V(0, -0.62f + 0.30f * d, -0.06f * d);
                break;
            case "press":
                for (int k = 0; k < 2; k++)
                {
                    float s = k == 0 ? 1 : -1;
                    p[3 + k] = Vector3.Lerp(V(0.32f * s, -0.32f, 0), V(0.23f * s, -0.77f, 0), t);
                    p[5 + k] = Vector3.Lerp(V(0.30f * s, -0.60f, 0), V(0.20f * s, -1.05f, 0), t);
                }
                break;
            case "curl":
                for (int k = 0; k < 2; k++)
                {
                    float s = k == 0 ? 1 : -1, a = Mathf.Lerp(0, 140, t) * Mathf.Deg2Rad;
                    p[5 + k] = V(0.22f * s, -0.20f + 0.26f * Mathf.Cos(a), 0.26f * Mathf.Sin(a));
                }
                break;
            case "hinge":
                float th = 75 * t * Mathf.Deg2Rad, back = -0.18f * t;
                for (int k = 0; k < 2; k++)
                {
                    float s = k == 0 ? 1 : -1;
                    p[7 + k] = V(0.11f * s, 0.02f * t, back);
                    p[1 + k] = V(0.19f * s, 0.02f * t - 0.48f * Mathf.Cos(th), back + 0.48f * Mathf.Sin(th));
                    p[3 + k] = p[1 + k] + new Vector3(0, -0.27f, 0);
                    p[5 + k] = p[1 + k] + new Vector3(0, -0.53f, 0);
                    p[9 + k] = V(0.11f * s, 0.45f, 0.03f * t);
                }
                p[0] = V(0, 0.02f * t - 0.66f * Mathf.Cos(th), back + 0.66f * Mathf.Sin(th));
                break;
        }
    }

    void Update()
    {
        float t = 0.5f - 0.5f * Mathf.Cos(Time.time * 2 * Mathf.PI / 3f);
        Pose(t);
        bool knees = cue == "knees_in", arms = cue == "uneven_arms" || cue == "swing";
        for (int i = 0; i < 13; i++)
        {
            joints[i].localPosition = p[i];
            bool alert = (knees && (i == 9 || i == 10)) || (arms && i >= 3 && i <= 6);
            joints[i].GetComponent<Renderer>().sharedMaterial = alert ? alertMaterial : i == 0 ? bodyMaterial : jointMaterial;
        }
        for (int i = 0; i < bones.Length; i++)
        {
            Vector3 a = p[Bones[i, 0]], b = p[Bones[i, 1]];
            bones[i].localPosition = (a + b) / 2;
            bones[i].localRotation = Quaternion.FromToRotation(Vector3.up, b - a);
            bones[i].localScale = new Vector3(0.07f, (b - a).magnitude / 2, 0.07f);
        }
        bool squat = rule == "squat" || rule == "box_squat";
        weightA.gameObject.SetActive(holdWeight);
        weightB.gameObject.SetActive(holdWeight && !squat);
        if (squat) { weightA.localPosition = (p[5] + p[6]) / 2; weightA.localRotation = Quaternion.Euler(0, 0, 90); }
        else { weightA.localPosition = p[5]; weightB.localPosition = p[6]; weightA.localRotation = Quaternion.identity; }
        arrowL.gameObject.SetActive(knees);
        arrowR.gameObject.SetActive(knees);
        float push = 0.16f + 0.05f * Mathf.Sin(Time.time * 6);
        arrowL.localPosition = p[9] + new Vector3(push, 0, 0.08f);
        arrowR.localPosition = p[10] + new Vector3(-push, 0, 0.08f);
        arrowR.localRotation = Quaternion.Euler(0, 0, 180);
    }
}

/// <summary>A dumbbell made of cylinders. Length in local units, along the x axis.</summary>
public static class Dumbbell
{
    public static Transform Build(Transform parent, Material plates, Material handle, float length)
    {
        var root = new GameObject("dumbbell").transform;
        root.SetParent(parent, false);
        Part(root, handle, 0, length * 0.5f, length * 0.12f);
        for (int s = -1; s <= 1; s += 2)
        {
            Part(root, plates, s * length * 0.30f, length * 0.14f, length * 0.46f);
            Part(root, plates, s * length * 0.43f, length * 0.12f, length * 0.34f);
        }
        return root;
    }

    static void Part(Transform root, Material m, float x, float width, float diameter)
    {
        var g = GameObject.CreatePrimitive(PrimitiveType.Cylinder);
        Object.Destroy(g.GetComponent<Collider>());
        g.GetComponent<Renderer>().sharedMaterial = m;
        g.transform.SetParent(root, false);
        g.transform.localPosition = new Vector3(x, 0, 0);
        g.transform.localRotation = Quaternion.Euler(0, 0, 90);
        g.transform.localScale = new Vector3(diameter, width / 2, diameter);
    }
}
