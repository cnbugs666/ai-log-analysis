import { useMemo } from 'react';
import { Navigate, Outlet, Route, Routes, useLocation, useNavigate } from 'react-router-dom';
import { Layout, Menu } from 'antd';
import { clearToken, getToken } from './api/client';
import AuditLogs from './pages/AuditLogs';
import Channels from './pages/Channels';
import HostGroups from './pages/HostGroups';
import Hosts from './pages/Hosts';
import LogSources from './pages/LogSources';
import Login from './pages/Login';
import Reports from './pages/Reports';
import Schedules from './pages/Schedules';
import Settings from './pages/Settings';

const NAV_ITEMS = [
  { key: '/reports', label: '分析报告' },
  { key: '/host-groups', label: '主机组' },
  { key: '/hosts', label: '主机' },
  { key: '/log-sources', label: '日志源' },
  { key: '/schedules', label: '定时巡检' },
  { key: '/channels', label: '通知渠道' },
  { key: '/audit-logs', label: '审计日志' },
  { key: '/settings', label: 'AI 设置' },
];

function MainLayout() {
  const location = useLocation();
  const navigate = useNavigate();
  const selected = useMemo(() => {
    const match = NAV_ITEMS.find(
      (item) => location.pathname === item.key || location.pathname.startsWith(`${item.key}/`),
    );
    return match?.key ?? '/reports';
  }, [location.pathname]);

  function handleLogout() {
    clearToken();
    navigate('/login', { replace: true });
  }

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Layout.Sider theme="light" width={208}>
        <div
          style={{
            height: 56,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            fontWeight: 600,
            gap: 8,
          }}
        >
          <img src="/logo.png" alt="logo" style={{ width: 32, height: 32 }} />
          AI 日志分析
        </div>
        <Menu
          mode="inline"
          selectedKeys={[selected]}
          items={NAV_ITEMS}
          onClick={({ key }) => navigate(key)}
        />
      </Layout.Sider>
      <Layout>
        <Layout.Header
          style={{
            background: '#fff',
            padding: '0 24px',
            display: 'flex',
            justifyContent: 'flex-end',
            alignItems: 'center',
          }}
        >
          <a
            onClick={handleLogout}
            style={{ cursor: 'pointer', color: '#1677ff' }}
          >
            退出登录
          </a>
        </Layout.Header>
        <Layout.Content style={{ padding: 24 }}>
          <Outlet />
        </Layout.Content>
      </Layout>
    </Layout>
  );
}

function RequireAuth() {
  if (!getToken()) {
    return <Navigate to="/login" replace />;
  }
  return <MainLayout />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route element={<RequireAuth />}>
        <Route path="/" element={<Navigate to="/reports" replace />} />
        <Route path="/reports" element={<Reports />} />
        <Route path="/reports/:id" element={<Reports />} />
        <Route path="/host-groups" element={<HostGroups />} />
        <Route path="/hosts" element={<Hosts />} />
        <Route path="/log-sources" element={<LogSources />} />
        <Route path="/schedules" element={<Schedules />} />
        <Route path="/channels" element={<Channels />} />
        <Route path="/audit-logs" element={<AuditLogs />} />
        <Route path="/settings" element={<Settings />} />
      </Route>
    </Routes>
  );
}
