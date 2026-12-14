// Power Query starter: point Folder.Files to the local results/powerbi directory after export.
let
    Source = Folder.Files("C:/path/to/healthcare-operations-lab/results/powerbi"),
    CsvFiles = Table.SelectRows(Source, each Text.EndsWith([Extension], ".csv")),
    Named = Table.AddColumn(CsvFiles, "TableName", each Text.BeforeDelimiter([Name], ".")),
    Imported = Table.AddColumn(
        Named,
        "Data",
        each Csv.Document([Content], [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv])
    )
in
    Imported
