namespace CamQuay;

/// <summary>One-time credentials remain in native controls until the user confirms.</summary>
internal sealed class LoginDialog : Form
{
    private readonly TextBox username = new() { Dock = DockStyle.Fill, TabIndex = 0 };
    private readonly TextBox password = new()
    {
        Dock = DockStyle.Fill, UseSystemPasswordChar = true, TabIndex = 1
    };

    internal LoginDialog(string ip, int port)
    {
        Text = "CamQuay 镜港 · 单次授权";
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = MinimizeBox = ShowInTaskbar = false;
        StartPosition = FormStartPosition.CenterParent;
        AutoScaleDimensions = new SizeF(96, 96);
        AutoScaleMode = AutoScaleMode.Dpi;
        AutoSize = true;
        AutoSizeMode = AutoSizeMode.GrowAndShrink;
        BackColor = Color.White;
        Padding = new Padding(22, 16, 22, 16);
        var form = new TableLayoutPanel
        {
            AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink, ColumnCount = 1,
            Dock = DockStyle.Fill, GrowStyle = TableLayoutPanelGrowStyle.AddRows
        };
        form.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 410));
        var confirm = new Button
        {
            Text = "授权读取", AutoSize = true, Padding = new Padding(12, 4, 12, 4),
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
            AutoSize = true, WrapContents = false, TabIndex = 2, Margin = new Padding(0, 10, 0, 0)
        };
        buttons.Controls.AddRange([confirm, cancel]);
        static Label Caption(string text) => new()
        {
            Text = text, AutoSize = true, Margin = new Padding(3, 9, 3, 4),
            ForeColor = Color.FromArgb(47, 65, 89)
        };
        var target = Caption($"https://{ip}:{port}/onvif/device_service");
        target.ForeColor = Color.FromArgb(37, 95, 227);
        username.AccessibleName = "ONVIF 账号";
        password.AccessibleName = "密码";
        form.Controls.AddRange([
            Caption("请核对设备地址，仅使用该设备已授权的 ONVIF 账号。"),
            target, Caption("ONVIF 账号"), username, Caption("密码"), password,
            Caption("仅用于本次读取，不保存账号和密码。认证失败后不会自动重试。"),
            buttons
        ]);
        Controls.Add(form);
        AcceptButton = confirm;
        CancelButton = cancel;
        confirm.Click += (_, _) =>
        {
            if (Request.ValidInput(username.Text, password.Text))
                DialogResult = DialogResult.OK;
            else
                MessageBox.Show(this, "账号需为 1–128 个字符，密码需为 1–256 个字符。请勿包含控制字符。",
                    Text, MessageBoxButtons.OK, MessageBoxIcon.Warning);
        };
        Shown += (_, _) => username.Focus();
    }

    internal (string Username, string Password)? Prompt(IWin32Window owner)
    {
        try
        {
            if (ShowDialog(owner) != DialogResult.OK) return null;
            return (username.Text, password.Text);
        }
        finally
        {
            username.Clear();
            username.ClearUndo();
            password.Clear();
            password.ClearUndo();
        }
    }
}
