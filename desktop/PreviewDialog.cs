using System.Net;

namespace CamQuay;

internal sealed record PreviewOptions(string MainPath, string? SubPath, NetworkCredential? Credential);

internal sealed class PreviewDialog : Form
{
    private readonly TextBox mainPath = Field("主码流路径", 1);
    private readonly TextBox subPath = Field("辅码流路径", 2);
    private readonly TextBox username = Field("预览账号", 3);
    private readonly TextBox password = Field("密码", 4);

    private static TextBox Field(string name, int index) => new()
    {
        Dock = DockStyle.Fill, AccessibleName = name, TabIndex = index
    };

    internal PreviewDialog(PreviewTarget target, SnapshotTemplate? template)
    {
        Text = "CamQuay 镜港 · 授权视频预览";
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = MinimizeBox = ShowInTaskbar = false;
        StartPosition = FormStartPosition.CenterParent;
        AutoScaleDimensions = new SizeF(96, 96);
        AutoScaleMode = AutoScaleMode.Dpi;
        AutoSize = true;
        AutoSizeMode = AutoSizeMode.GrowAndShrink;
        BackColor = Color.White;
        Padding = new Padding(22, 16, 22, 16);
        password.UseSystemPasswordChar = true;

        var form = new TableLayoutPanel
        {
            AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink, ColumnCount = 1,
            Dock = DockStyle.Fill, GrowStyle = TableLayoutPanelGrowStyle.AddRows
        };
        form.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 440));
        static Label Caption(string text) => new()
        {
            Text = text, AutoSize = true, Margin = new Padding(3, 8, 3, 3),
            ForeColor = Color.FromArgb(47, 65, 89)
        };
        var address = Caption($"https://{target.Ip}:{target.Port}");
        address.ForeColor = Color.FromArgb(37, 95, 227);
        var consent = new CheckBox
        {
            Text = "我已核对设备地址，并获准预览该设备的画面。",
            AutoSize = true, TabIndex = 5, Margin = new Padding(3, 12, 3, 3)
        };
        var confirm = new Button
        {
            Text = "授权预览", AutoSize = true, Enabled = false, Padding = new Padding(12, 4, 12, 4),
            FlatStyle = FlatStyle.Flat, BackColor = Color.FromArgb(37, 95, 227),
            ForeColor = Color.White, TabIndex = 0
        };
        var cancel = new Button
        {
            Text = "取消", AutoSize = true, DialogResult = DialogResult.Cancel,
            Padding = new Padding(12, 4, 12, 4), TabIndex = 1
        };
        var buttons = new FlowLayoutPanel
        {
            Dock = DockStyle.Fill, FlowDirection = FlowDirection.RightToLeft,
            AutoSize = true, WrapContents = false, TabIndex = 6, Margin = new Padding(0, 10, 0, 0)
        };
        buttons.Controls.AddRange([confirm, cancel]);
        form.Controls.AddRange([
            address,
            Caption("填写以 / 开头的 MJPEG 或 JPEG 路径，勿包含网址、账号或密码。")
        ]);
        if (template != null)
        {
            form.Controls.Add(Caption($"{template.Name} JPEG 示例（可选） · 请按型号核对通道和认证方式。"));
            var row = new FlowLayoutPanel { AutoSize = true, WrapContents = false, TabIndex = 0 };
            var channel = new ComboBox
            {
                DropDownStyle = ComboBoxStyle.DropDownList, Width = 88, AccessibleName = "快照通道",
                TabIndex = 0
            };
            for (int i = 1; i <= 64; i++) channel.Items.Add(i);
            var fill = new Button { Text = "填入主路径", AutoSize = true, Enabled = false, TabIndex = 1 };
            string? Suggestion() => template.ForEmptyField(channel.SelectedIndex + 1, mainPath.Text);
            channel.SelectedIndexChanged += (_, _) => fill.Enabled = Suggestion() != null;
            mainPath.TextChanged += (_, _) => fill.Enabled = Suggestion() != null;
            fill.Click += (_, _) =>
            {
                if (Suggestion() is not string path) return;
                consent.Checked = false;
                mainPath.Text = path;
                mainPath.Focus();
            };
            row.Controls.AddRange([Caption("通道"), channel, fill]);
            form.Controls.Add(row);
        }
        form.Controls.AddRange([
            Caption("主码流路径（必填）"), mainPath,
            Caption("辅码流路径（选填，留空时无法切换）"), subPath,
            Caption("预览账号（允许匿名预览时，账号和密码均留空）"), username,
            Caption("密码"), password,
            Caption("仅用于本次预览，不保存路径、账号或密码。"),
            consent, buttons
        ]);
        Controls.Add(form);
        AcceptButton = confirm;
        CancelButton = cancel;
        consent.CheckedChanged += (_, _) => confirm.Enabled = consent.Checked;
        confirm.Click += (_, _) =>
        {
            if (!consent.Checked || !ValidPath(mainPath) || (subPath.TextLength > 0 && !ValidPath(subPath)))
                return;
            if ((username.TextLength > 0 || password.TextLength > 0) &&
                !Request.ValidInput(username.Text, password.Text))
            {
                MessageBox.Show(this, "请同时填写账号和密码，或同时留空。账号最多 128 个字符，密码最多 256 个字符，请勿包含控制字符。",
                    Text, MessageBoxButtons.OK, MessageBoxIcon.Warning);
                (username.TextLength == 0 ? username : password).Focus();
                return;
            }
            DialogResult = DialogResult.OK;
        };
        Shown += (_, _) => mainPath.Focus();

        bool ValidPath(TextBox input)
        {
            try
            {
                JpegFeed.Endpoint(target.Ip, target.Port, input.Text);
                return true;
            }
            catch (InvalidDataException ex)
            {
                MessageBox.Show(this, ex.Message, Text, MessageBoxButtons.OK, MessageBoxIcon.Warning);
                input.Focus();
                return false;
            }
        }
    }

    internal PreviewOptions? Prompt(IWin32Window owner)
    {
        try
        {
            if (ShowDialog(owner) != DialogResult.OK) return null;
            return new PreviewOptions(mainPath.Text, subPath.TextLength == 0 ? null : subPath.Text,
                username.TextLength == 0 ? null : new NetworkCredential(username.Text, password.Text));
        }
        finally
        {
            foreach (var field in new[] { mainPath, subPath, username, password })
            {
                field.Clear();
                field.ClearUndo();
            }
        }
    }
}
