namespace CamQuay;

/// <summary>One-time credentials remain in native controls until the user confirms.</summary>
internal sealed class LoginDialog : Form
{
    private readonly TextBox username = new() { Dock = DockStyle.Fill, TabIndex = 0 };
    private readonly TextBox password = new()
    {
        Dock = DockStyle.Fill, UseSystemPasswordChar = true, TabIndex = 1
    };

    internal LoginDialog(string ip, int port) : this(ip, port, null, "", false) { }

    internal LoginDialog(PreviewTarget target, string kind, string value, bool apply)
        : this(target.Ip, target.Port, kind, value, apply) { }

    internal LoginDialog(PreviewTarget target, string next, int prefix, bool apply)
        : this(target.Ip, target.Port, "network",
            $"原地址 {target.Ip}/{prefix} → 新地址 {next}/{prefix}\nHTTPS 端口 {target.Port} 保持不变。", apply) { }

    private LoginDialog(string ip, int port, string? kind, string value, bool apply)
    {
        var configuring = kind != null;
        var network = kind == "network";
        Text = "CamQuay 镜港 · " + (apply ? "确认写入设备" : configuring ? "配置只读预检" : "单次授权");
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
        form.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, configuring ? 470 : 410));
        var confirm = new Button
        {
            Text = apply ? (network ? "确认更改 IP 地址" : "确认写入此设备") : configuring ? "授权只读预检" : "授权读取",
            AutoSize = true, Padding = new Padding(12, 4, 12, 4),
            FlatStyle = FlatStyle.Flat, BackColor = apply ? Color.Firebrick : Color.FromArgb(37, 95, 227),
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
            AutoSize = true, WrapContents = false, TabIndex = 3, Margin = new Padding(0, 10, 0, 0)
        };
        buttons.Controls.AddRange([confirm, cancel]);
        static Label Caption(string text) => new()
        {
            Text = text, UseMnemonic = false, AutoSize = true, Margin = new Padding(3, 9, 3, 4),
            ForeColor = Color.FromArgb(47, 65, 89)
        };
        var service = kind is "osd" or "bitrate" ? "media_service" : "device_service";
        var target = Caption($"https://{ip}:{port}/onvif/{service}");
        target.ForeColor = Color.FromArgb(37, 95, 227);
        username.AccessibleName = "ONVIF 账号";
        password.AccessibleName = "密码";
        form.Controls.Add(Caption("请核对设备地址，仅使用该设备已授权的 ONVIF 账号。"));
        form.Controls.Add(target);
        if (configuring)
        {
            var (plan, risk) = kind switch
            {
                "name" => ($"ONVIF 名称 Scope → {value}", "依赖该名称的管理平台可能需要更新设备信息。"),
                "time" => ("手动校时 → 本机当前 UTC（保留时区与夏令时）\n仅适用于手动模式。遇到 NTP 模式将停止此批操作并保留原设置。",
                    "请核对电脑时钟。校时会影响录像时间戳。"),
                "osd" => ($"现有 OSD 纯文本 → {value}", "视频画面和后续录像中的叠加文字会改变。"),
                "bitrate" => ($"编码码率上限 → {value} kbps", "调整码率可能影响画质、带宽占用和正在播放的画面。"),
                "network" => (value, "请先核实新地址空闲。更改 IP 可能导致设备断联或需要重启，无法自动回滚。仅在新地址验证成功后才同步台账。"),
                _ => throw new InvalidDataException("不支持的配置操作。")
            };
            var description = Caption(plan);
            description.MaximumSize = new Size(458, 0);
            form.Controls.Add(description);
            var notice = Caption(apply ? risk : "本次仅预检并读取当前设置，不写入设备。");
            notice.MaximumSize = new Size(458, 0);
            if (apply) notice.ForeColor = Color.Firebrick;
            form.Controls.Add(notice);
        }
        form.Controls.AddRange([Caption("ONVIF 账号"), username, Caption("密码"), password,
            Caption(configuring ? "账号和密码仅用于本次操作，不保存，也不用于其他设备。" :
                "仅用于本次读取，不保存账号和密码。认证失败后不会自动重试。")]);
        if (apply)
        {
            var consent = new CheckBox
            {
                Text = network ? "我已获授权，已确认新地址空闲，了解断联风险并同意更改 IP。"
                    : "我已获授权，确认将上述设置实际写入这台设备。",
                AutoSize = true, TabIndex = 2, Margin = new Padding(3, 12, 3, 3)
            };
            confirm.Enabled = false;
            consent.CheckedChanged += (_, _) => confirm.Enabled = consent.Checked;
            form.Controls.Add(consent);
        }
        form.Controls.Add(buttons);
        Controls.Add(form);
        if (!apply) AcceptButton = confirm;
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
