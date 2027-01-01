// Offline adapter. Never invokes the UI driver or reads the Windows clipboard.
using System;
using System.IO;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;
using WeintekMcp.Models;
using WeintekMcp.Services;

Console.InputEncoding = Console.OutputEncoding = new UTF8Encoding(false);
var json = new JsonSerializerOptions {
    PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
    DefaultIgnoreCondition = JsonIgnoreCondition.WhenWritingNull,
    Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping
};
try {
    var codec = new EbClipboardEngine();
    if (args.Length == 1) {
        var parsed = EbClipboardEngine.ParseClipboardBlob(File.ReadAllBytes(args[0]));
        Console.WriteLine(JsonSerializer.Serialize(parsed, json));
    } else {
        var pages = JsonSerializer.Deserialize<EbObjectSpec[][]>(Console.In.ReadToEnd(), json)
            ?? throw new InvalidDataException("Expected an array of pages");
        foreach (var page in pages) {
            if (page.Length == 0 || Array.Exists(page, o => !string.IsNullOrEmpty(o.Template)))
                throw new InvalidDataException("Empty page or custom template");
            var bytes = codec.BuildClipboardBlob(page);
            var parsed = EbClipboardEngine.ParseClipboardBlob(bytes);
            Console.WriteLine(JsonSerializer.Serialize(new { parsed, bytes }, json));
        }
    }
    return 0;
} catch (Exception ex) {
    Console.Error.WriteLine(ex.Message);
    return 2;
}
