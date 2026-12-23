using System;
using System.IO;
using System.Net.Sockets;
using System.Text;
using System.Threading;
using UnityEngine;

// Messages sent by the Python hub (one JSON object per line).
[Serializable] public class HubHeader { public string type; }

[Serializable] public class MarkerPose { public int id; public float[] pos; public float[] up; public float[] normal; }

[Serializable]
public class FrameMessage { public string jpg; public int w; public int h; public float hfov; public MarkerPose[] markers; }

[Serializable]
public class TrackedObject { public string id; public string label; public bool hidden; public float x, y, w, h; }

[Serializable]
public class ArState
{
    public string screen = "S01", exercise = "", rule = "", cue = "", cue_text = "", mode = "normal";
    public int reps, target, countdown;
    public float yaw;
    public TrackedObject[] objects = new TrackedObject[0];
}

/// <summary>TCP client of the FITSYNC hub. Reads on a background thread and reconnects by itself.</summary>
public class HubClient : MonoBehaviour
{
    public string host = "127.0.0.1";
    public int port = 65434;

    public bool Connected { get; private set; }

    readonly object gate = new object();
    FrameMessage frame;
    ArState state;
    Thread thread;
    TcpClient tcp;
    volatile bool running;

    void Awake()
    {
        string[] args = Environment.GetCommandLineArgs();
        for (int i = 0; i < args.Length - 1; i++)
            if (args[i] == "-port") port = int.Parse(args[i + 1]);
        running = true;
        thread = new Thread(Loop) { IsBackground = true };
        thread.Start();
    }

    /// <summary>Newest camera picture since the last call, or null.</summary>
    public FrameMessage TakeFrame() { lock (gate) { var f = frame; frame = null; return f; } }

    /// <summary>Newest workout state since the last call, or null.</summary>
    public ArState TakeState() { lock (gate) { var s = state; state = null; return s; } }

    void Loop()
    {
        while (running)
        {
            try
            {
                using (tcp = new TcpClient())
                {
                    tcp.NoDelay = true;
                    tcp.Connect(host, port);
                    NetworkStream stream = tcp.GetStream();
                    byte[] hello = Encoding.UTF8.GetBytes("{\"type\":\"hello\",\"role\":\"ar\"}\n");
                    stream.Write(hello, 0, hello.Length);
                    Connected = true;
                    using (var reader = new StreamReader(stream, Encoding.UTF8, false, 1 << 16))
                    {
                        string line;
                        while (running && (line = reader.ReadLine()) != null) Handle(line);
                    }
                }
            }
            catch (Exception) { /* hub not running yet: try again */ }
            Connected = false;
            if (running) Thread.Sleep(1000);
        }
    }

    void Handle(string line)
    {
        // the type is always the first field, so large pictures are parsed only once
        if (line.StartsWith("{\"type\":\"frame\""))
        {
            var f = JsonUtility.FromJson<FrameMessage>(line);
            lock (gate) frame = f;
        }
        else if (line.StartsWith("{\"type\":\"ar_state\""))
        {
            var s = JsonUtility.FromJson<ArState>(line);
            lock (gate) state = s;
        }
    }

    void OnDestroy()
    {
        running = false;
        try { tcp?.Close(); } catch (Exception) { }
    }
}
